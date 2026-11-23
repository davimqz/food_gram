from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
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
class ScoredRecommendation:
    restaurant: Restaurant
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


def restaurant_similarity(candidate: Restaurant, visited: Restaurant) -> float:
    cuisine = 1.0 if candidate.cuisine.casefold() == visited.cuisine.casefold() else 0.0
    return (
        0.60 * cuisine
        + 0.25 * price_proximity(candidate.price_range, visited.price_range)
        + 0.15 * neighborhood_match(candidate.neighborhood, visited.neighborhood)
    )


def _means(values: dict[tuple[int, int], list[int]]) -> dict[tuple[int, int], float]:
    return {key: fmean(ratings) for key, ratings in values.items()}


def _explanation(contributions: dict[str, float]) -> str:
    labels = {
        "cuisine": "compatibilidade gastronômica",
        "similar_users": "avaliações de usuários semelhantes",
        "history": "semelhança com seu histórico",
        "location": "localização",
        "price": "faixa de preço",
        "popularity": "popularidade",
    }
    strongest = sorted(contributions, key=lambda key: (-contributions[key], key))[:2]
    return "Destaques: " + " e ".join(labels[key] for key in strongest) + "."


async def score_recommendations(
    session: AsyncSession, user_id: int, limit: int = 20
) -> list[ScoredRecommendation]:
    user = await session.get(User, user_id)
    if user is None:
        return []

    restaurants = list(
        (await session.execute(select(Restaurant).order_by(Restaurant.id))).scalars()
    )
    review_rows = (
        await session.execute(
            select(Review.user_id, Review.restaurant_id, Review.rating).order_by(
                Review.id
            )
        )
    ).all()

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
            votes / (votes + BAYESIAN_MINIMUM_VOTES) * float(candidate.rating_avg)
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
                restaurant=candidate,
                total_score=total_score,
                factors=factors,
                contributions=contributions,
                explanation=_explanation(contributions),
            )
        )

    return sorted(scored, key=lambda item: (-item.total_score, item.restaurant.id))[
        :limit
    ]


async def recompute_all_recommendations(session: AsyncSession, limit: int = 20) -> int:
    user_ids = list(
        (await session.execute(select(User.id).order_by(User.id))).scalars().all()
    )
    generated_at = datetime.now(UTC)
    stored = 0
    for user_id in user_ids:
        recommendations = await score_recommendations(session, user_id, limit=limit)
        await session.execute(
            delete(Recommendation).where(Recommendation.user_id == user_id)
        )
        await session.execute(
            insert(RecommendationRun)
            .values(user_id=user_id, generated_at=generated_at)
            .on_conflict_do_update(
                index_elements=[RecommendationRun.user_id],
                set_={"generated_at": generated_at},
            )
        )
        for item in recommendations:
            session.add(
                Recommendation(
                    user_id=user_id,
                    restaurant_id=item.restaurant.id,
                    total_score=item.total_score,
                    factors=item.factors,
                    contributions=item.contributions,
                    explanation=item.explanation,
                    generated_at=generated_at,
                )
            )
            stored += 1
    return stored
