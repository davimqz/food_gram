"""Etapa 2 — cobertura mínima das constraints que existem para prevenir
concorrência ruim (ver docs/concurrency.md): like duplicado, follow duplicado,
self-follow e rating fora do intervalo permitido."""

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import Follow, Like, Restaurant, Review, User


async def _make_user(session, suffix: str) -> User:
    user = User(
        username=f"user_{suffix}", email=f"{suffix}@test.com", display_name="Test"
    )
    session.add(user)
    await session.flush()
    return user


async def _make_restaurant(session, suffix: str) -> Restaurant:
    restaurant = Restaurant(
        name=f"Restaurant {suffix}",
        cuisine="italiana",
        price_range=2,
        address="Rua X, 1",
    )
    session.add(restaurant)
    await session.flush()
    return restaurant


async def test_duplicate_like_is_rejected(db_session):
    user = await _make_user(db_session, "like1")
    restaurant = await _make_restaurant(db_session, "like1")
    db_session.add(Like(user_id=user.id, restaurant_id=restaurant.id))
    await db_session.flush()

    db_session.add(Like(user_id=user.id, restaurant_id=restaurant.id))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_duplicate_follow_is_rejected(db_session):
    a = await _make_user(db_session, "followA")
    b = await _make_user(db_session, "followB")
    db_session.add(Follow(follower_id=a.id, followee_id=b.id))
    await db_session.flush()

    db_session.add(Follow(follower_id=a.id, followee_id=b.id))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_self_follow_is_rejected(db_session):
    user = await _make_user(db_session, "self")
    db_session.add(Follow(follower_id=user.id, followee_id=user.id))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_review_rating_out_of_range_is_rejected(db_session):
    user = await _make_user(db_session, "rating")
    restaurant = await _make_restaurant(db_session, "rating")
    db_session.add(Review(user_id=user.id, restaurant_id=restaurant.id, rating=6))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_restaurant_like_count_cannot_be_negative(db_session):
    restaurant = await _make_restaurant(db_session, "negative_likes")
    restaurant.like_count = -1

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_restaurant_rating_sum_must_match_rating_bounds(db_session):
    restaurant = await _make_restaurant(db_session, "invalid_rating_sum")
    restaurant.rating_count = 2
    restaurant.rating_sum = 11

    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_user_can_review_same_restaurant_more_than_once(db_session):
    """Diário de visitas: revisitar e reavaliar não é um erro, é o produto."""
    user = await _make_user(db_session, "diary")
    restaurant = await _make_restaurant(db_session, "diary")
    db_session.add(Review(user_id=user.id, restaurant_id=restaurant.id, rating=4))
    db_session.add(Review(user_id=user.id, restaurant_id=restaurant.id, rating=5))
    await db_session.flush()

    result = await db_session.execute(
        select(Review).where(
            Review.user_id == user.id, Review.restaurant_id == restaurant.id
        )
    )
    ratings = sorted(r.rating for r in result.scalars().all())
    assert ratings == [4, 5]
