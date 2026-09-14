from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class FollowCreate(BaseModel):
    follower_id: int = Field(gt=0)
    followee_id: int = Field(gt=0)


class FollowResult(BaseModel):
    following: bool = True
    created: bool


class LikeCreate(BaseModel):
    user_id: int = Field(gt=0)


class LikeResult(BaseModel):
    liked: bool = True
    created: bool
    like_count: int


class FeedReview(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rating: int
    text: str | None
    created_at: datetime


class FeedAuthor(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    display_name: str


class FeedRestaurant(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    cuisine: str
    price_range: int
    rating_avg: float
    rating_count: int
    like_count: int


class FeedItem(BaseModel):
    review: FeedReview
    author: FeedAuthor
    restaurant: FeedRestaurant
