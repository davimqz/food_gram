from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Follow, Like, Restaurant, Review, User
from app.schemas.social import (
    FeedItem,
    FollowCreate,
    FollowResult,
    LikeCreate,
    LikeResult,
)

router = APIRouter(tags=["social"])


async def _require_user(session: AsyncSession, user_id: int) -> None:
    if await session.get(User, user_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="usuario nao encontrado"
        )


@router.post(
    "/follow", response_model=FollowResult, status_code=status.HTTP_201_CREATED
)
async def follow_user(
    payload: FollowCreate,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> FollowResult:
    if payload.follower_id == payload.followee_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="usuario nao pode seguir a si mesmo",
        )

    await _require_user(session, payload.follower_id)
    await _require_user(session, payload.followee_id)

    stmt = (
        insert(Follow)
        .values(follower_id=payload.follower_id, followee_id=payload.followee_id)
        .on_conflict_do_nothing(constraint="uq_follow_pair")
        .returning(Follow.id)
    )
    try:
        created = (await session.execute(stmt)).scalar_one_or_none() is not None
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="usuario nao encontrado",
        ) from None

    if not created:
        response.status_code = status.HTTP_200_OK
    return FollowResult(created=created)


@router.post(
    "/restaurants/{restaurant_id}/like",
    response_model=LikeResult,
    status_code=status.HTTP_201_CREATED,
)
async def like_restaurant(
    restaurant_id: int,
    payload: LikeCreate,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> LikeResult:
    await _require_user(session, payload.user_id)
    if await session.get(Restaurant, restaurant_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="restaurante nao encontrado",
        )

    insert_stmt = (
        insert(Like)
        .values(user_id=payload.user_id, restaurant_id=restaurant_id)
        .on_conflict_do_nothing(constraint="uq_like_user_restaurant")
        .returning(Like.id)
    )
    try:
        created = (await session.execute(insert_stmt)).scalar_one_or_none() is not None
        if created:
            count_stmt = (
                update(Restaurant)
                .where(Restaurant.id == restaurant_id)
                .values(like_count=Restaurant.like_count + 1)
                .returning(Restaurant.like_count)
            )
            like_count = (await session.execute(count_stmt)).scalar_one()
        else:
            like_count = (
                await session.execute(
                    select(Restaurant.like_count).where(Restaurant.id == restaurant_id)
                )
            ).scalar_one()
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="usuario ou restaurante nao encontrado",
        ) from None

    if not created:
        response.status_code = status.HTTP_200_OK
    return LikeResult(created=created, like_count=like_count)


@router.get("/users/{user_id}/feed", response_model=list[FeedItem])
async def get_feed(
    user_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> list[FeedItem]:
    await _require_user(session, user_id)

    followed_users = select(Follow.followee_id).where(Follow.follower_id == user_id)
    stmt = (
        select(Review, User, Restaurant)
        .join(User, User.id == Review.user_id)
        .join(Restaurant, Restaurant.id == Review.restaurant_id)
        .where((Review.user_id == user_id) | Review.user_id.in_(followed_users))
        .order_by(Review.created_at.desc(), Review.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).all()
    return [
        FeedItem(review=review, author=author, restaurant=restaurant)
        for review, author, restaurant in rows
    ]
