from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.restaurant import RestaurantRead


class RecommendationItem(BaseModel):
    restaurant: RestaurantRead
    total_score: float
    factors: dict[str, float]
    contributions: dict[str, float]
    explanation: str


class RecommendationResponse(BaseModel):
    status: Literal["ready", "pending"]
    generated_at: datetime | None
    items: list[RecommendationItem]
