from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RestaurantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    cuisine: str = Field(min_length=1, max_length=60)
    price_range: int = Field(ge=1, le=4)
    address: str = Field(min_length=1, max_length=255)
    neighborhood: str | None = Field(default=None, min_length=1, max_length=80)


class RestaurantUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    cuisine: str | None = Field(default=None, min_length=1, max_length=60)
    price_range: int | None = Field(default=None, ge=1, le=4)
    address: str | None = Field(default=None, min_length=1, max_length=255)
    neighborhood: str | None = Field(default=None, min_length=1, max_length=80)


class RestaurantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    cuisine: str
    price_range: int
    address: str
    neighborhood: str | None
    rating_avg: float
    rating_count: int
    like_count: int
    created_at: datetime
