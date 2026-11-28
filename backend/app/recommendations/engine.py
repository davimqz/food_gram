import asyncio
from collections import defaultdict
from concurrent.futures import Executor, ProcessPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from multiprocessing import get_context
from statistics import fmean

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Recommendation, RecommendationRun, Restaurant, Review, User

WEIGHTS = {
    "cuisine": 0.30,
    "similar_users": 0.25,
    "history": 0.20,
    "location": 0.10,
    "price": 0.10,
    "popularity": 0.05,
}
NEUTRAL = 0.5
BAYESIAN_MINIMUM_VOTES = 5


@dataclass(frozen=True)
class UserSnapshot:
    id: int
    home_neighborhood: str | None


@dataclass(frozen=True)
class RestaurantSnapshot:
    id: int
    cuisine: str
    price_range: int
    neighborhood: str | None
    rating_avg: float
    rating_count: int


@dataclass(frozen=True)
class RecommendationSnapshot:
    users: tuple[UserSnapshot, ...]
    restaurants: tuple[RestaurantSnapshot, ...]
    reviews: tuple[tuple[int, int, int], ...]


@dataclass(frozen=True)
class ScoredRecommendation:
    restaurant_id: int
    total_score: float
    factors: dict[str, float]
    contributions: dict[str, float]
    explanation: str


def normalize_rating(rating: float) -> float:
    return max(0.0, min(1.0, (rating - 1.0) / 4.0))


def price_proximity(left: float, right: float) -> float:
    return max(0.0, 1.0 - abs(left - right) / 3.0)


def neighborhood_match(left: str | None, right: str | None) -> float:
    if not left or not right:
        return NEUTRAL
    return 1.0 if left.casefold() == right.casefold() else 0.0


def restaurant_similarity(
    candidate: Restaurant | RestaurantSnapshot,
    visited: Restaurant | RestaurantSnapshot,
) -> float:
    cuisine = 1.0 if candidate.cuisine.casefold() == visited.cuisine.casefold() else 0.0
    return (
        0.60 * cuisine
        + 0.25 * price_proximity(candidate.price_range, visited.price_range)
        + 0.15 * neighborhood_match(candidate.neighborhood, visited.neighborhood)
    )


def _means(values: dict[tuple[int, int], list[int]]) -> dict[tuple[int, int], float]:
    return {key: fmean(ratings) for key, ratings in values.items()}


def _explanation(
    factors: dict[str, float], contributions: dict[str, float], votes: int
) -> str:
    labels = {
        "cuisine": "compatibilidade gastronômica",
        "similar_users": "avaliações de usuários semelhantes",
        "history": "semelhança com seu histórico",
        "location": "localização",
        "price": "faixa de preço",
        "popularity": "popularidade",
    }
    # Sem avaliacoes, a popularidade vem so da media global, nao do restaurante.
    supported = [
        key
        for key in contributions
        if factors[key] > NEUTRAL and (key != "popularity" or votes > 0)
    ]
    if not supported:
        return "Ainda não há dados suficientes para destacar um motivo."
    strongest = sorted(supported, key=lambda key: (-contributions[key], key))[:2]
    return "Destaques: " + " e ".join(labels[key] for key in strongest) + "."


def score_recommendations_from_snapshot(
    snapshot: RecommendationSnapshot, user_id: int, limit: int = 20
) -> list[ScoredRecommendation]:
    user = next((item for item in snapshot.users if item.id == user_id), None)
    if user is None:
        return []

    restaurants = snapshot.restaurants
    review_rows = snapshot.reviews
    grouped: dict[tuple[int, int], list[int]] = defaultdict(list)
    for review_user_id, restaurant_id, raw_rating in review_rows:
        grouped[(review_user_id, restaurant_id)].append(raw_rating)
    averages = _means(grouped)
    user_ratings = {
        restaurant_id: average_rating
        for (review_user_id, restaurant_id), average_rating in averages.items()
        if review_user_id == user_id
    }
    reviewed_ids = set(user_ratings)
    restaurant_by_id = {restaurant.id: restaurant for restaurant in restaurants}

    cuisine_ratings: dict[str, list[float]] = defaultdict(list)
    for restaurant_id, average_rating in user_ratings.items():
        restaurant = restaurant_by_id.get(restaurant_id)
        if restaurant is not None:
            cuisine_ratings[restaurant.cuisine.casefold()].append(average_rating)

    other_by_user: dict[int, dict[int, float]] = defaultdict(dict)
    for (other_user_id, restaurant_id), average_rating in averages.items():
        if other_user_id != user_id:
            other_by_user[other_user_id][restaurant_id] = average_rating

    similar_weights: dict[int, float] = {}
    for other_user_id, ratings in other_by_user.items():
        common = sorted(reviewed_ids.intersection(ratings))
        if len(common) >= 2:
            similar_weights[other_user_id] = fmean(
                1.0 - abs(user_ratings[item] - ratings[item]) / 4.0 for item in common
            )

    preferred_price: float | None = None
    if user_ratings:
        weighted_sum = sum(
            restaurant_by_id[item].price_range * rating
            for item, rating in user_ratings.items()
            if item in restaurant_by_id
        )
        rating_sum = sum(
            rating for item, rating in user_ratings.items() if item in restaurant_by_id
        )
        if rating_sum:
            preferred_price = weighted_sum / rating_sum

    positive_history = [
        restaurant_by_id[item]
        for item, rating in user_ratings.items()
        if rating >= 4 and item in restaurant_by_id
    ]
    global_mean = (
        fmean(float(rating) for _, _, rating in review_rows) if review_rows else 3.0
    )

    scored: list[ScoredRecommendation] = []
    for candidate in restaurants:
        if candidate.id in reviewed_ids:
            continue

        cuisine_values = cuisine_ratings.get(candidate.cuisine.casefold())
        cuisine_factor = (
            normalize_rating(fmean(cuisine_values)) if cuisine_values else NEUTRAL
        )
        similar_ratings = [
            (weight, ratings[candidate.id])
            for other_user_id, weight in similar_weights.items()
            if (ratings := other_by_user[other_user_id]).get(candidate.id) is not None
        ]
        similar_factor = NEUTRAL
        similar_weight_sum = sum(weight for weight, _ in similar_ratings)
        if similar_weight_sum:
            similar_factor = normalize_rating(
                sum(weight * rating for weight, rating in similar_ratings)
                / similar_weight_sum
            )

        history_factor = NEUTRAL
        if positive_history:
            similarities = sorted(
                (
                    restaurant_similarity(candidate, visited)
                    for visited in positive_history
                ),
                reverse=True,
            )[:3]
            history_factor = fmean(similarities)

        location_factor = neighborhood_match(
            user.home_neighborhood, candidate.neighborhood
        )
        price_factor = (
            price_proximity(candidate.price_range, preferred_price)
            if preferred_price is not None
            else NEUTRAL
        )
        votes = candidate.rating_count
        bayesian_rating = (
            votes / (votes + BAYESIAN_MINIMUM_VOTES) * candidate.rating_avg
            + BAYESIAN_MINIMUM_VOTES / (votes + BAYESIAN_MINIMUM_VOTES) * global_mean
        )
        popularity_factor = normalize_rating(bayesian_rating)

        factors = {
            "cuisine": cuisine_factor,
            "similar_users": similar_factor,
            "history": history_factor,
            "location": location_factor,
            "price": price_factor,
            "popularity": popularity_factor,
        }
        factors = {key: round(value, 6) for key, value in factors.items()}
        contributions = {
            key: round(factors[key] * weight, 6) for key, weight in WEIGHTS.items()
        }
        total_score = round(sum(contributions.values()), 6)
        scored.append(
            ScoredRecommendation(
                restaurant_id=candidate.id,
                total_score=total_score,
                factors=factors,
                contributions=contributions,
                explanation=_explanation(factors, contributions, votes),
            )
        )

    return sorted(scored, key=lambda item: (-item.total_score, item.restaurant_id))[
        :limit
    ]


async def load_recommendation_snapshot(
    session: AsyncSession,
) -> RecommendationSnapshot:
    users = tuple(
        UserSnapshot(id=user_id, home_neighborhood=home_neighborhood)
        for user_id, home_neighborhood in (
            await session.execute(
                select(User.id, User.home_neighborhood).order_by(User.id)
            )
        ).all()
    )
    restaurants = tuple(
        RestaurantSnapshot(
            id=restaurant_id,
            cuisine=cuisine,
            price_range=price_range,
            neighborhood=neighborhood,
            rating_avg=float(rating_avg),
            rating_count=rating_count,
        )
        for (
            restaurant_id,
            cuisine,
            price_range,
            neighborhood,
            rating_avg,
            rating_count,
        ) in (
            await session.execute(
                select(
                    Restaurant.id,
                    Restaurant.cuisine,
                    Restaurant.price_range,
                    Restaurant.neighborhood,
                    Restaurant.rating_avg,
                    Restaurant.rating_count,
                ).order_by(Restaurant.id)
            )
        ).all()
    )
    reviews = tuple(
        (user_id, restaurant_id, rating)
        for user_id, restaurant_id, rating in (
            await session.execute(
                select(Review.user_id, Review.restaurant_id, Review.rating).order_by(
                    Review.id
                )
            )
        ).all()
    )
    return RecommendationSnapshot(users=users, restaurants=restaurants, reviews=reviews)


async def score_recommendations(
    session: AsyncSession, user_id: int, limit: int = 20
) -> list[ScoredRecommendation]:
    return score_recommendations_from_snapshot(
        await load_recommendation_snapshot(session), user_id, limit
    )


def split_user_ids(
    user_ids: tuple[int, ...], process_count: int
) -> list[tuple[int, ...]]:
    if process_count < 1:
        raise ValueError("process_count must be at least 1")
    workers = min(process_count, len(user_ids))
    if workers == 0:
        return []
    return [user_ids[index::workers] for index in range(workers)]


def score_recommendation_chunk(
    snapshot: RecommendationSnapshot, user_ids: tuple[int, ...], limit: int
) -> dict[int, list[ScoredRecommendation]]:
    return {
        user_id: score_recommendations_from_snapshot(snapshot, user_id, limit)
        for user_id in user_ids
    }


async def score_all_recommendations(
    snapshot: RecommendationSnapshot,
    *,
    limit: int = 20,
    process_count: int = 1,
    executor: Executor | None = None,
) -> dict[int, list[ScoredRecommendation]]:
    user_ids = tuple(user.id for user in snapshot.users)
    chunks = split_user_ids(user_ids, process_count)
    if not chunks:
        return {}
    if len(chunks) == 1:
        return score_recommendation_chunk(snapshot, chunks[0], limit)

    owned_executor = executor is None
    pool = executor or ProcessPoolExecutor(
        max_workers=len(chunks), mp_context=get_context("spawn")
    )
    try:
        loop = asyncio.get_running_loop()
        partial_results = await asyncio.gather(
            *(
                loop.run_in_executor(
                    pool, score_recommendation_chunk, snapshot, chunk, limit
                )
                for chunk in chunks
            )
        )
    finally:
        if owned_executor:
            pool.shutdown(wait=True, cancel_futures=True)

    return {
        user_id: items
        for result in partial_results
        for user_id, items in result.items()
    }


async def recompute_all_recommendations(
    session: AsyncSession,
    limit: int = 20,
    *,
    process_count: int = 1,
    executor: Executor | None = None,
) -> int:
    snapshot = await load_recommendation_snapshot(session)
    scored_by_user = await score_all_recommendations(
        snapshot,
        limit=limit,
        process_count=process_count,
        executor=executor,
    )
    user_ids = tuple(user.id for user in snapshot.users)
    generated_at = datetime.now(UTC)
    if user_ids:
        await session.execute(
            delete(Recommendation).where(Recommendation.user_id.in_(user_ids))
        )
        run_insert = insert(RecommendationRun).values(
            [{"user_id": user_id, "generated_at": generated_at} for user_id in user_ids]
        )
        await session.execute(
            run_insert.on_conflict_do_update(
                index_elements=[RecommendationRun.user_id],
                set_={"generated_at": run_insert.excluded.generated_at},
            )
        )

    values = [
        {
            "user_id": user_id,
            "restaurant_id": item.restaurant_id,
            "total_score": item.total_score,
            "factors": item.factors,
            "contributions": item.contributions,
            "explanation": item.explanation,
            "generated_at": generated_at,
        }
        for user_id in user_ids
        for item in scored_by_user[user_id]
    ]
    if values:
        await session.execute(insert(Recommendation), values)
    return len(values)
