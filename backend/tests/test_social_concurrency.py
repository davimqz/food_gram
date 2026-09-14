"""Etapa 5 — concorrencia real de likes com uma conexao por requisicao."""

import asyncio
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.fixture
async def real_client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def _create_user(client, suffix: str):
    response = await client.post(
        "/users",
        json={
            "username": f"concurrent_{suffix}",
            "email": f"concurrent_{suffix}@test.com",
            "display_name": suffix,
        },
    )
    assert response.status_code == 201
    return response.json()


async def _create_restaurant(client, suffix: str):
    response = await client.post(
        "/restaurants",
        json={
            "name": f"Concurrent Likes {suffix}",
            "cuisine": "regional",
            "price_range": 2,
            "address": "Rua Concorrente, 2",
        },
    )
    assert response.status_code == 201
    return response.json()


async def test_distinct_concurrent_likes_do_not_lose_updates(real_client):
    suffix = uuid4().hex[:8]
    restaurant = await _create_restaurant(real_client, suffix)
    users = await asyncio.gather(
        *[_create_user(real_client, f"{suffix}_{index}") for index in range(20)]
    )

    try:
        responses = await asyncio.gather(
            *[
                real_client.post(
                    f"/restaurants/{restaurant['id']}/like",
                    json={"user_id": user["id"]},
                )
                for user in users
            ]
        )

        assert all(response.status_code == 201 for response in responses)
        current = await real_client.get(f"/restaurants/{restaurant['id']}")
        assert current.json()["like_count"] == len(users)
    finally:
        await real_client.delete(f"/restaurants/{restaurant['id']}")
        await asyncio.gather(
            *[real_client.delete(f"/users/{user['id']}") for user in users]
        )


async def test_same_user_concurrent_likes_are_counted_once(real_client):
    suffix = uuid4().hex[:8]
    restaurant = await _create_restaurant(real_client, suffix)
    user = await _create_user(real_client, suffix)

    try:
        responses = await asyncio.gather(
            *[
                real_client.post(
                    f"/restaurants/{restaurant['id']}/like",
                    json={"user_id": user["id"]},
                )
                for _ in range(20)
            ]
        )

        assert sum(response.status_code == 201 for response in responses) == 1
        assert sum(response.status_code == 200 for response in responses) == 19
        current = await real_client.get(f"/restaurants/{restaurant['id']}")
        assert current.json()["like_count"] == 1
    finally:
        await real_client.delete(f"/restaurants/{restaurant['id']}")
        await real_client.delete(f"/users/{user['id']}")
