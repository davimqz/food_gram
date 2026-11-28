from dataclasses import replace

import pytest
from sqlalchemy import select

from app.models import OutboxEvent, Restaurant
from app.recommendations.engine import (
    NEUTRAL,
    RecommendationSnapshot,
    RestaurantSnapshot,
    UserSnapshot,
    load_recommendation_snapshot,
    neighborhood_match,
    price_proximity,
    recompute_all_recommendations,
    restaurant_similarity,
    score_all_recommendations,
    score_recommendations,
    score_recommendations_from_snapshot,
    split_user_ids,
)
from app.worker.recommendations import process_job_in_session


async def _user(client, username: str, neighborhood: str | None = None):
    response = await client.post(
        "/users",
        json={
            "username": username,
            "email": f"{username}@test.com",
            "display_name": username,
            "home_neighborhood": neighborhood,
        },
    )
    assert response.status_code == 201
    return response.json()


async def _restaurant(
    client,
    name: str,
    cuisine: str,
    price: int,
    neighborhood: str | None = None,
):
    response = await client.post(
        "/restaurants",
        json={
            "name": name,
            "cuisine": cuisine,
            "price_range": price,
            "address": "Rua Teste",
            "neighborhood": neighborhood,
        },
    )
    assert response.status_code == 201
    return response.json()


async def _review(client, user_id: int, restaurant_id: int, rating: int):
    response = await client.post(
        "/reviews",
        json={
            "user_id": user_id,
            "restaurant_id": restaurant_id,
            "rating": rating,
        },
    )
    assert response.status_code == 201


def test_normalized_similarity_factors():
    left = Restaurant(
        id=1,
        name="A",
        cuisine="Italiana",
        price_range=2,
        address="A",
        neighborhood="Centro",
    )
    right = Restaurant(
        id=2,
        name="B",
        cuisine="italiana",
        price_range=2,
        address="B",
        neighborhood="centro",
    )
    assert price_proximity(1, 4) == 0
    assert price_proximity(2, 2) == 1
    assert neighborhood_match(None, "Centro") == NEUTRAL
    assert neighborhood_match("CENTRO", "centro") == 1
    assert restaurant_similarity(left, right) == 1


async def test_all_factors_and_reviewed_restaurants_are_excluded(client, db_session):
    target = await _user(client, "target", "Centro")
    similar = await _user(client, "similar", "Outro")
    visited_one = await _restaurant(client, "Visitado 1", "italiana", 2, "Centro")
    visited_two = await _restaurant(client, "Visitado 2", "tailandesa", 2, "Centro")
    candidate = await _restaurant(client, "Candidato", "italiana", 2, "Centro")

    for user in (target, similar):
        await _review(client, user["id"], visited_one["id"], 5)
        await _review(client, user["id"], visited_two["id"], 5)
    await _review(client, similar["id"], candidate["id"], 5)

    scored = await score_recommendations(db_session, target["id"])
    assert [item.restaurant_id for item in scored] == [candidate["id"]]
    assert scored[0].factors == {
        "cuisine": 1.0,
        "similar_users": 1.0,
        "history": 0.7,
        "location": 1.0,
        "price": 1.0,
        "popularity": 1.0,
    }
    assert scored[0].total_score == 0.94


async def test_cold_start_is_deterministic_and_popularity_led(client, db_session):
    cold = await _user(client, "cold")
    reviewer = await _user(client, "popular_reviewer")
    popular = await _restaurant(client, "Popular", "regional", 2)
    sparse = await _restaurant(client, "Sparse", "regional", 2)
    await _review(client, reviewer["id"], popular["id"], 5)
    await _review(client, reviewer["id"], sparse["id"], 1)

    first = await score_recommendations(db_session, cold["id"])
    second = await score_recommendations(db_session, cold["id"])
    assert [item.restaurant_id for item in first] == [popular["id"], sparse["id"]]
    assert [item.total_score for item in first] == [item.total_score for item in second]
    for item in first:
        assert all(
            item.factors[key] == NEUTRAL
            for key in ("cuisine", "similar_users", "history", "location", "price")
        )


async def test_parallel_and_sequential_scoring_are_identical(client, db_session):
    users = [await _user(client, f"parallel_{index}") for index in range(3)]
    restaurants = [
        await _restaurant(client, f"Parallel {index}", "regional", 2)
        for index in range(4)
    ]
    for index, user in enumerate(users):
        await _review(client, user["id"], restaurants[index]["id"], index + 3)

    snapshot = await load_recommendation_snapshot(db_session)
    sequential = await score_all_recommendations(snapshot, process_count=1)
    parallel = await score_all_recommendations(snapshot, process_count=2)
    assert parallel == sequential
    assert split_user_ids((1, 2), 4) == [(1,), (2,)]


def test_process_count_must_be_positive():
    with pytest.raises(ValueError):
        split_user_ids((1,), 0)


async def test_review_creates_outbox_event_in_same_commit(client, db_session):
    user = await _user(client, "outbox")
    restaurant = await _restaurant(client, "Outbox", "regional", 1)
    await _review(client, user["id"], restaurant["id"], 4)

    event = (
        (await db_session.execute(select(OutboxEvent).order_by(OutboxEvent.id.desc())))
        .scalars()
        .first()
    )
    assert event is not None
    assert event.event_type == "review.created"
    assert event.payload["user_id"] == user["id"]
    assert event.published_at is None


async def test_persisted_recommendation_api_and_duplicate_job(client, db_session):
    user = await _user(client, "stored")
    restaurant = await _restaurant(client, "Stored", "regional", 2)

    assert await process_job_in_session(db_session, "review.created:123") is True
    assert await process_job_in_session(db_session, "review.created:123") is False
    await db_session.flush()

    response = await client.get(f"/recommendations?user_id={user['id']}")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["items"][0]["restaurant"]["id"] == restaurant["id"]
    assert set(body["items"][0]["factors"]) == {
        "cuisine",
        "similar_users",
        "history",
        "location",
        "price",
        "popularity",
    }


async def test_pending_and_missing_user_responses(client, db_session):
    user = await _user(client, "pending")
    response = await client.get(f"/recommendations?user_id={user['id']}")
    assert response.json() == {"status": "pending", "generated_at": None, "items": []}

    await recompute_all_recommendations(db_session)
    response = await client.get(f"/recommendations?user_id={user['id']}")
    assert response.json()["status"] == "ready"
    assert response.json()["items"] == []
    assert response.json()["generated_at"] is not None
    assert (await client.get("/recommendations?user_id=999999")).status_code == 404


def _snapshot(restaurant_votes: int) -> RecommendationSnapshot:
    return RecommendationSnapshot(
        users=(UserSnapshot(id=1, home_neighborhood="Centro"),),
        restaurants=(
            RestaurantSnapshot(
                id=10,
                cuisine="regional",
                price_range=2,
                neighborhood="Centro",
                rating_avg=5.0 if restaurant_votes else 0.0,
                rating_count=restaurant_votes,
            ),
        ),
        reviews=((2, 99, 5),),
    )


def test_explanation_highlights_only_factors_backed_by_data():
    [item] = score_recommendations_from_snapshot(_snapshot(0), 1)
    assert item.factors["similar_users"] == NEUTRAL
    assert item.factors["popularity"] > NEUTRAL
    assert item.explanation == "Destaques: localização."

    [item] = score_recommendations_from_snapshot(_snapshot(3), 1)
    assert item.explanation == "Destaques: localização e popularidade."


def test_explanation_admits_when_there_is_nothing_to_highlight():
    snapshot = replace(_snapshot(0), users=(UserSnapshot(1, None),))
    [item] = score_recommendations_from_snapshot(snapshot, 1)
    assert item.explanation == "Ainda não há dados suficientes para destacar um motivo."
