"""Etapa 4 — criacao de avaliacao, atualizacao da media do restaurante e diario."""


async def _create_user(client, username="reviewer"):
    resp = await client.post(
        "/users",
        json={
            "username": username,
            "email": f"{username}@test.com",
            "display_name": "R",
        },
    )
    return resp.json()


async def _create_restaurant(client, name="Restaurante Review"):
    resp = await client.post(
        "/restaurants",
        json={
            "name": name,
            "cuisine": "italiana",
            "price_range": 2,
            "address": "Rua Y",
        },
    )
    return resp.json()


async def test_create_review_updates_restaurant_average(client):
    user = await _create_user(client)
    restaurant = await _create_restaurant(client)

    resp = await client.post(
        "/reviews",
        json={"user_id": user["id"], "restaurant_id": restaurant["id"], "rating": 4},
    )
    assert resp.status_code == 201

    resp = await client.get(f"/restaurants/{restaurant['id']}")
    body = resp.json()
    assert body["rating_count"] == 1
    assert float(body["rating_avg"]) == 4.0

    resp = await client.post(
        "/reviews",
        json={"user_id": user["id"], "restaurant_id": restaurant["id"], "rating": 5},
    )
    assert resp.status_code == 201

    resp = await client.get(f"/restaurants/{restaurant['id']}")
    body = resp.json()
    assert body["rating_count"] == 2
    assert float(body["rating_avg"]) == 4.5


async def test_create_review_for_missing_user_is_404(client):
    restaurant = await _create_restaurant(client)
    resp = await client.post(
        "/reviews",
        json={"user_id": 999999, "restaurant_id": restaurant["id"], "rating": 3},
    )
    assert resp.status_code == 404


async def test_create_review_for_missing_restaurant_is_404(client):
    user = await _create_user(client)
    resp = await client.post(
        "/reviews", json={"user_id": user["id"], "restaurant_id": 999999, "rating": 3}
    )
    assert resp.status_code == 404


async def test_create_review_invalid_rating_is_422(client):
    user = await _create_user(client)
    restaurant = await _create_restaurant(client)
    resp = await client.post(
        "/reviews",
        json={"user_id": user["id"], "restaurant_id": restaurant["id"], "rating": 0},
    )
    assert resp.status_code == 422


async def test_diary_lists_user_reviews_most_recent_first(client):
    user = await _create_user(client)
    r1 = await _create_restaurant(client, name="Primeiro")
    r2 = await _create_restaurant(client, name="Segundo")

    await client.post(
        "/reviews", json={"user_id": user["id"], "restaurant_id": r1["id"], "rating": 3}
    )
    await client.post(
        "/reviews", json={"user_id": user["id"], "restaurant_id": r2["id"], "rating": 5}
    )

    resp = await client.get(f"/users/{user['id']}/reviews")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 2
    assert body[0]["restaurant_id"] == r2["id"]
    assert body[1]["restaurant_id"] == r1["id"]


async def test_diary_for_missing_user_is_404(client):
    resp = await client.get("/users/999999/reviews")
    assert resp.status_code == 404


async def test_deleting_restaurant_with_reviews_cascades(client):
    """Regressao: o FK tem ON DELETE CASCADE no banco, mas o SQLAlchemy so respeita
    isso sem tentar (e falhar) colocar NULL no FK antes se a relationship declarar
    passive_deletes=True (ver app/models.py)."""
    user = await _create_user(client)
    restaurant = await _create_restaurant(client)
    await client.post(
        "/reviews",
        json={"user_id": user["id"], "restaurant_id": restaurant["id"], "rating": 4},
    )

    resp = await client.delete(f"/restaurants/{restaurant['id']}")
    assert resp.status_code == 204

    resp = await client.get(f"/users/{user['id']}/reviews")
    assert resp.json() == []
