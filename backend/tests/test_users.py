"""Etapa 3 — cobertura minima do CRUD de usuarios."""


async def test_create_and_get_user(client):
    resp = await client.post(
        "/users",
        json={"username": "davi", "email": "davi@test.com", "display_name": "Davi"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["username"] == "davi"

    resp = await client.get(f"/users/{body['id']}")
    assert resp.status_code == 200
    assert resp.json()["email"] == "davi@test.com"


async def test_create_user_duplicate_username_conflicts(client):
    payload = {"username": "dup", "email": "a@test.com", "display_name": "A"}
    resp = await client.post("/users", json=payload)
    assert resp.status_code == 201

    payload2 = {"username": "dup", "email": "b@test.com", "display_name": "B"}
    resp = await client.post("/users", json=payload2)
    assert resp.status_code == 409


async def test_create_user_duplicate_username_case_insensitive_conflicts(client):
    resp = await client.post(
        "/users",
        json={"username": "CaseTest", "email": "case1@test.com", "display_name": "A"},
    )
    assert resp.status_code == 201
    assert resp.json()["username"] == "casetest"

    resp = await client.post(
        "/users",
        json={"username": "casetest", "email": "case2@test.com", "display_name": "B"},
    )
    assert resp.status_code == 409


async def test_update_user_rejects_unknown_field(client):
    resp = await client.post(
        "/users",
        json={
            "username": "strictpatch",
            "email": "strictpatch@test.com",
            "display_name": "S",
        },
    )
    user_id = resp.json()["id"]

    resp = await client.patch(f"/users/{user_id}", json={"username": "hacked"})
    assert resp.status_code == 422


async def test_create_user_invalid_email_is_rejected(client):
    resp = await client.post(
        "/users",
        json={"username": "bademail", "email": "not-an-email", "display_name": "X"},
    )
    assert resp.status_code == 422


async def test_get_user_not_found(client):
    resp = await client.get("/users/999999")
    assert resp.status_code == 404


async def test_get_user_by_username_is_case_insensitive(client):
    await client.post(
        "/users",
        json={
            "username": "LookupUser",
            "email": "lookup@test.com",
            "display_name": "L",
        },
    )

    resp = await client.get("/users/by-username/LOOKUPUSER")

    assert resp.status_code == 200
    assert resp.json()["username"] == "lookupuser"


async def test_get_user_by_username_not_found(client):
    resp = await client.get("/users/by-username/missing-user")
    assert resp.status_code == 404


async def test_update_user_display_name(client):
    resp = await client.post(
        "/users",
        json={"username": "editme", "email": "editme@test.com", "display_name": "Old"},
    )
    user_id = resp.json()["id"]

    resp = await client.patch(f"/users/{user_id}", json={"display_name": "New"})
    assert resp.status_code == 200
    assert resp.json()["display_name"] == "New"


async def test_delete_user(client):
    resp = await client.post(
        "/users",
        json={
            "username": "deleteme",
            "email": "deleteme@test.com",
            "display_name": "D",
        },
    )
    user_id = resp.json()["id"]

    resp = await client.delete(f"/users/{user_id}")
    assert resp.status_code == 204

    resp = await client.get(f"/users/{user_id}")
    assert resp.status_code == 404


async def test_delete_user_removes_their_reviews_and_likes_from_totals(client):
    ids = []
    for name in ("leaver", "stayer"):
        resp = await client.post(
            "/users",
            json={"username": name, "email": f"{name}@test.com", "display_name": name},
        )
        ids.append(resp.json()["id"])
    leaver, stayer = ids
    resp = await client.post(
        "/restaurants",
        json={
            "name": "Totais",
            "cuisine": "regional",
            "price_range": 2,
            "address": "Rua Teste",
        },
    )
    restaurant_id = resp.json()["id"]
    for user_id, rating in ((leaver, 5), (leaver, 4), (stayer, 2)):
        await client.post(
            "/reviews",
            json={
                "user_id": user_id,
                "restaurant_id": restaurant_id,
                "rating": rating,
            },
        )
    for user_id in ids:
        await client.post(
            f"/restaurants/{restaurant_id}/like", json={"user_id": user_id}
        )

    assert (await client.delete(f"/users/{leaver}")).status_code == 204

    body = (await client.get(f"/restaurants/{restaurant_id}")).json()
    assert body["rating_count"] == 1
    assert float(body["rating_avg"]) == 2
    assert body["like_count"] == 1

    assert (await client.delete(f"/users/{stayer}")).status_code == 204

    body = (await client.get(f"/restaurants/{restaurant_id}")).json()
    assert body["rating_count"] == 0
    assert float(body["rating_avg"]) == 0
    assert body["like_count"] == 0
