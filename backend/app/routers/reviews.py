from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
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

    # Update atomico: a nova media eh calculada em cima do valor atual da linha no
    # banco (rating_avg, rating_count), num unico UPDATE. Nao ha ciclo
    # ler-calcular-escrever na aplicacao, entao duas avaliacoes concorrentes no mesmo
    # restaurante nao perdem uma atualizacao (ver docs/concurrency.md).
    await session.execute(
        update(Restaurant)
        .where(Restaurant.id == payload.restaurant_id)
        .values(
            rating_avg=(
                (Restaurant.rating_avg * Restaurant.rating_count + payload.rating)
                / (Restaurant.rating_count + 1)
            ),
            rating_count=Restaurant.rating_count + 1,
        )
    )

    try:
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
