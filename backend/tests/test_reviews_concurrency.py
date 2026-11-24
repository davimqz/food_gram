"""Etapa 4 — o requisito central: N avaliacoes concorrentes no mesmo restaurante nao
podem perder atualizacao (docs/concurrency.md). Este teste NAO usa a fixture `client`
(que amarra toda requisicao a uma unica sessao/transacao) porque isso seria concorrencia
falsa - cada requisicao aqui precisa da sua propria conexao de verdade, como aconteceria
em producao com N requisicoes HTTP simultaneas."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import SessionLocal
from app.main import app
from app.models import Restaurant


@pytest.fixture
async def real_client():
    """Cliente sem override de get_session: cada requisicao usa sua propria sessao,
    contra o mesmo banco foodgram_test (ver conftest.py)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def test_concurrent_reviews_do_not_lose_updates(real_client):
    user_resp = await real_client.post(
        "/users",
        json={
            "username": "concurrent_u",
            "email": "concurrent@test.com",
            "display_name": "C",
        },
    )
    user_id = user_resp.json()["id"]

    restaurant_resp = await real_client.post(
        "/restaurants",
        json={
            "name": "Concurrent Bistro",
            "cuisine": "francêsa",
            "price_range": 3,
            "address": "Rua Concorrente, 1",
        },
    )
    restaurant_id = restaurant_resp.json()["id"]

    ratings = [4, 5, 4, 3, 2, 5, 4, 1, 2, 1, 3, 3, 3, 2, 3, 3, 2, 3, 3, 3]

    try:
        results = await asyncio.gather(
            *[
                real_client.post(
                    "/reviews",
                    json={
                        "user_id": user_id,
                        "restaurant_id": restaurant_id,
                        "rating": rating,
                    },
                )
                for rating in ratings
            ]
        )
        assert all(r.status_code == 201 for r in results)

        final = await real_client.get(f"/restaurants/{restaurant_id}")
        body = final.json()

        assert body["rating_count"] == len(ratings)
        assert float(body["rating_avg"]) == sum(ratings) / len(ratings)
        async with SessionLocal() as session:
            stored = await session.get(Restaurant, restaurant_id)
            assert stored is not None
            assert stored.rating_sum == sum(ratings)
    finally:
        await real_client.delete(f"/restaurants/{restaurant_id}")
        await real_client.delete(f"/users/{user_id}")
