from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import Numeric, cast, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import OutboxEvent, Restaurant, Review, User
from app.schemas.review import ReviewCreate, ReviewRead

router = APIRouter(tags=["reviews"])


@router.post("/reviews", response_model=ReviewRead, status_code=status.HTTP_201_CREATED)
async def create_review(
    payload: ReviewCreate, session: AsyncSession = Depends(get_session)
) -> Review:
    # session.get() nao pode ser paralelizado com asyncio.gather aqui: as duas
    # buscas compartilham a mesma AsyncSession/conexao, e AsyncSession nao suporta
    # operacoes concorrentes na mesma instancia (testado - trava o pool de conexoes).
    # asyncio.gather so vale para operacoes em sessoes/conexoes independentes.
    if await session.get(User, payload.user_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="usuario nao encontrado"
        )
    restaurant = await session.get(Restaurant, payload.restaurant_id)
    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="restaurante nao encontrado"
        )

    review = Review(
        user_id=payload.user_id,
        restaurant_id=payload.restaurant_id,
        rating=payload.rating,
        text=payload.text,
    )
    session.add(review)
    try:
        await session.flush()
        session.add(
            OutboxEvent(
                event_type="review.created",
                aggregate_id=review.id,
                payload={
                    "review_id": review.id,
                    "user_id": payload.user_id,
                    "restaurant_id": payload.restaurant_id,
                },
            )
        )

        # Sum and count are exact integers updated in one statement. The displayed
        # average is derived from them, so concurrent reviews cannot lose updates and
        # repeated two-decimal rounding cannot accumulate drift.
        new_rating_sum = Restaurant.rating_sum + payload.rating
        new_rating_count = Restaurant.rating_count + 1
        await session.execute(
            update(Restaurant)
            .where(Restaurant.id == payload.restaurant_id)
            .values(
                rating_sum=new_rating_sum,
                rating_count=new_rating_count,
                rating_avg=cast(new_rating_sum, Numeric(10, 2)) / new_rating_count,
            )
        )
        await session.commit()
    except IntegrityError:
        # usuario/restaurante existiam na checagem acima mas foram apagados antes do
        # commit (corrida com um DELETE concorrente) - 404 em vez de 500.
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="usuario ou restaurante nao encontrado",
        ) from None
    await session.refresh(review)
    return review


@router.get("/users/{user_id}/reviews", response_model=list[ReviewRead])
async def get_user_reviews(
    user_id: int, session: AsyncSession = Depends(get_session)
) -> list[Review]:
    if await session.get(User, user_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="usuario nao encontrado"
        )

    result = await session.execute(
        select(Review)
        .where(Review.user_id == user_id)
        .order_by(Review.created_at.desc(), Review.id.desc())
    )
    return list(result.scalars().all())
