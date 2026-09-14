"""Etapa 5 — follow, like atomico e feed social."""


async def _create_user(client, suffix: str):
    response = await client.post(
        "/users",
        json={
            "username": f"social_{suffix}",
            "email": f"social_{suffix}@test.com",
            "display_name": suffix,
        },
    )
    return response.json()


async def _create_restaurant(client, suffix: str):
    response = await client.post(
        "/restaurants",
        json={
            "name": f"Social Restaurant {suffix}",
            "cuisine": "regional",
            "price_range": 2,
            "address": "Rua Social, 1",
        },
    )
    return response.json()


async def test_follow_is_idempotent(client):
    follower = await _create_user(client, "follower")
    followee = await _create_user(client, "followee")
    payload = {"follower_id": follower["id"], "followee_id": followee["id"]}

    first = await client.post("/follow", json=payload)
    duplicate = await client.post("/follow", json=payload)

    assert first.status_code == 201
    assert first.json() == {"following": True, "created": True}
    assert duplicate.status_code == 200
    assert duplicate.json() == {"following": True, "created": False}


async def test_follow_rejects_self_follow(client):
    user = await _create_user(client, "self_follow")

    response = await client.post(
        "/follow", json={"follower_id": user["id"], "followee_id": user["id"]}
    )

    assert response.status_code == 409


async def test_follow_missing_user_is_404(client):
    user = await _create_user(client, "missing_follow")

    response = await client.post(
        "/follow", json={"follower_id": user["id"], "followee_id": 999999}
    )

    assert response.status_code == 404


async def test_like_is_idempotent_and_updates_counter(client):
    user = await _create_user(client, "liker")
    restaurant = await _create_restaurant(client, "liked")

    first = await client.post(
        f"/restaurants/{restaurant['id']}/like", json={"user_id": user["id"]}
    )
    duplicate = await client.post(
        f"/restaurants/{restaurant['id']}/like", json={"user_id": user["id"]}
    )

    assert first.status_code == 201
    assert first.json() == {"liked": True, "created": True, "like_count": 1}
    assert duplicate.status_code == 200
    assert duplicate.json() == {"liked": True, "created": False, "like_count": 1}

    current = await client.get(f"/restaurants/{restaurant['id']}")
    assert current.json()["like_count"] == 1


async def test_like_missing_resource_is_404(client):
    user = await _create_user(client, "missing_like")

    missing_restaurant = await client.post(
        "/restaurants/999999/like", json={"user_id": user["id"]}
    )
    missing_user = await client.post(
        "/restaurants/999999/like", json={"user_id": 999999}
    )

    assert missing_restaurant.status_code == 404
    assert missing_user.status_code == 404


async def test_feed_contains_self_and_followed_reviews_only(client):
    viewer = await _create_user(client, "viewer")
    followed = await _create_user(client, "followed")
    stranger = await _create_user(client, "stranger")
    restaurant = await _create_restaurant(client, "feed")

    await client.post(
        "/follow", json={"follower_id": viewer["id"], "followee_id": followed["id"]}
    )
    for user, rating in ((viewer, 3), (followed, 5), (stranger, 1)):
        await client.post(
            "/reviews",
            json={
                "user_id": user["id"],
                "restaurant_id": restaurant["id"],
                "rating": rating,
            },
        )

    response = await client.get(f"/users/{viewer['id']}/feed")

    assert response.status_code == 200
    items = response.json()
    assert [item["author"]["id"] for item in items] == [followed["id"], viewer["id"]]
    assert all(item["restaurant"]["id"] == restaurant["id"] for item in items)


async def test_feed_pagination_and_missing_user(client):
    user = await _create_user(client, "feed_page")
    restaurant = await _create_restaurant(client, "feed_page")
    for rating in (2, 3, 4):
        await client.post(
            "/reviews",
            json={
                "user_id": user["id"],
                "restaurant_id": restaurant["id"],
                "rating": rating,
            },
        )

    page = await client.get(
        f"/users/{user['id']}/feed", params={"limit": 1, "offset": 1}
    )
    missing = await client.get("/users/999999/feed")

    assert page.status_code == 200
    assert len(page.json()) == 1
    assert page.json()[0]["review"]["rating"] == 3
    assert missing.status_code == 404
