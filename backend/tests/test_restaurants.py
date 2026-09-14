"""Etapa 3 — cobertura minima do CRUD de restaurantes e do GET /restaurants."""


async def _create_restaurant(client, **overrides):
    payload = {
        "name": "Cantina da Praca",
        "cuisine": "italiana",
        "price_range": 2,
        "address": "Rua X, 1",
    }
    payload.update(overrides)
    return await client.post("/restaurants", json=payload)


async def test_create_and_get_restaurant(client):
    resp = await _create_restaurant(client)
    assert resp.status_code == 201
    body = resp.json()
    assert body["rating_avg"] == 0
    assert body["rating_count"] == 0
    assert body["like_count"] == 0

    resp = await client.get(f"/restaurants/{body['id']}")
    assert resp.status_code == 200
    assert resp.json()["name"] == "Cantina da Praca"


async def test_create_restaurant_invalid_price_range_is_rejected(client):
    resp = await _create_restaurant(client, price_range=9)
    assert resp.status_code == 422


async def test_list_restaurants_filters_by_cuisine(client):
    await _create_restaurant(client, name="A", cuisine="japonesa")
    await _create_restaurant(client, name="B", cuisine="italiana")

    resp = await client.get("/restaurants", params={"cuisine": "japonesa"})
    assert resp.status_code == 200
    names = [r["name"] for r in resp.json()]
    assert names == ["A"]


async def test_get_restaurant_not_found(client):
    resp = await client.get("/restaurants/999999")
    assert resp.status_code == 404


async def test_update_restaurant(client):
    resp = await _create_restaurant(client)
    restaurant_id = resp.json()["id"]

    resp = await client.patch(f"/restaurants/{restaurant_id}", json={"price_range": 4})
    assert resp.status_code == 200
    assert resp.json()["price_range"] == 4


async def test_update_restaurant_rejects_unknown_field(client):
    """rating_avg/rating_count nao sao editaveis por PATCH - so via POST /reviews
    (Etapa 4), com update atomico. Um campo desconhecido no payload deve ser 422, nao
    silenciosamente ignorado."""
    resp = await _create_restaurant(client)
    restaurant_id = resp.json()["id"]

    resp = await client.patch(f"/restaurants/{restaurant_id}", json={"rating_avg": 5.0})
    assert resp.status_code == 422


async def test_delete_restaurant(client):
    resp = await _create_restaurant(client)
    restaurant_id = resp.json()["id"]

    resp = await client.delete(f"/restaurants/{restaurant_id}")
    assert resp.status_code == 204

    resp = await client.get(f"/restaurants/{restaurant_id}")
    assert resp.status_code == 404
