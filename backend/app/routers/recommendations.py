from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Recommendation, RecommendationRun, Restaurant, User
from app.schemas.recommendation import RecommendationItem, RecommendationResponse
from app.schemas.restaurant import RestaurantRead

router = APIRouter(tags=["recommendations"])


@router.get("/recommendations", response_model=RecommendationResponse)
async def get_recommendations(
    user_id: int = Query(gt=0),
    limit: int = Query(default=20, ge=1, le=20),
    session: AsyncSession = Depends(get_session),
) -> RecommendationResponse:
    if await session.get(User, user_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="usuario nao encontrado"
        )

    run = await session.get(RecommendationRun, user_id)
    if run is None:
        return RecommendationResponse(status="pending", generated_at=None, items=[])

    rows = (
        await session.execute(
            select(Recommendation, Restaurant)
            .join(Restaurant, Restaurant.id == Recommendation.restaurant_id)
            .where(Recommendation.user_id == user_id)
            .order_by(Recommendation.total_score.desc(), Restaurant.id)
            .limit(limit)
        )
    ).all()
    items = [
        RecommendationItem(
            restaurant=RestaurantRead.model_validate(restaurant),
            total_score=float(recommendation.total_score),
            factors=recommendation.factors,
            contributions=recommendation.contributions,
            explanation=recommendation.explanation,
        )
        for recommendation, restaurant in rows
    ]
    return RecommendationResponse(
        status="ready",
        generated_at=run.generated_at,
        items=items,
    )
