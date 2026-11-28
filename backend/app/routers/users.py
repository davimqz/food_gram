from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import Numeric, cast, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Like, Restaurant, Review, User
from app.schemas.user import UserCreate, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


async def _discount_user_activity(session: AsyncSession, user_id: int) -> None:
    review_totals = {
        restaurant_id: (rating_sum, rating_count)
        for restaurant_id, rating_sum, rating_count in await session.execute(
            select(Review.restaurant_id, func.sum(Review.rating), func.count())
            .where(Review.user_id == user_id)
            .group_by(Review.restaurant_id)
        )
    }
    liked_ids = set(
        await session.scalars(select(Like.restaurant_id).where(Like.user_id == user_id))
    )
    # Ordem fixa para que exclusoes concorrentes nao entrem em deadlock.
    for restaurant_id in sorted(review_totals.keys() | liked_ids):
        rating_sum, rating_count = review_totals.get(restaurant_id, (0, 0))
        new_sum = Restaurant.rating_sum - rating_sum
        new_count = Restaurant.rating_count - rating_count
        await session.execute(
            update(Restaurant)
            .where(Restaurant.id == restaurant_id)
            .values(
                rating_sum=new_sum,
                rating_count=new_count,
                rating_avg=func.coalesce(
                    cast(new_sum, Numeric(10, 2)) / func.nullif(new_count, 0), 0
                ),
                like_count=Restaurant.like_count - int(restaurant_id in liked_ids),
            )
        )


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreate, session: AsyncSession = Depends(get_session)
) -> User:
    user = User(**payload.model_dump())
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="username ou email ja em uso"
        ) from None
    await session.refresh(user)
    return user


@router.get("/by-username/{username}", response_model=UserRead)
async def get_user_by_username(
    username: str, session: AsyncSession = Depends(get_session)
) -> User:
    normalized = username.lower()
    user = (
        await session.execute(select(User).where(User.username == normalized))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="usuario nao encontrado"
        )
    return user


@router.get("/{user_id}", response_model=UserRead)
async def get_user(user_id: int, session: AsyncSession = Depends(get_session)) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="usuario nao encontrado"
        )
    return user


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(
    user_id: int, payload: UserUpdate, session: AsyncSession = Depends(get_session)
) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="usuario nao encontrado"
        )
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    await session.commit()
    await session.refresh(user)
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: int, session: AsyncSession = Depends(get_session)
) -> None:
    # O lock faz novas avaliacoes e likes deste usuario esperarem a exclusao, entao
    # os totais descontados abaixo sao exatamente os das linhas removidas em cascata.
    user = await session.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="usuario nao encontrado"
        )
    await _discount_user_activity(session, user_id)
    await session.delete(user)
    await session.commit()
