import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

from app.config import settings


def database_dsn() -> str:
    return (
        f"postgresql://{settings.postgres_user}:{settings.postgres_password}"
        f"@{settings.postgres_host}:{settings.postgres_port}/{settings.postgres_db}"
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.pool = await asyncpg.create_pool(database_dsn(), min_size=1, max_size=20)
    app.state.arrival_lock = asyncio.Lock()
    app.state.arrival_count = 0
    app.state.arrival_barrier = asyncio.Event()
    try:
        yield
    finally:
        await app.state.pool.close()


app = FastAPI(
    title="food_gram unsafe like demonstration",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)


class UnsafeLikeRequest(BaseModel):
    user_id: int = Field(gt=0)


class UnsafeLikeResponse(BaseModel):
    created: bool
    like_count: int


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/restaurants/{restaurant_id}/unsafe-like",
    response_model=UnsafeLikeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def unsafe_like(
    restaurant_id: int, payload: UnsafeLikeRequest
) -> UnsafeLikeResponse:
    """Demonstra intencionalmente lost updates no ciclo ler-modificar-escrever.

    Esta aplicação existe apenas no perfil ``unsafe-demo`` do Compose. A pausa torna a
    corrida reproduzível: requisições paralelas leem o mesmo contador antes da escrita.
    """
    pool: asyncpg.Pool = app.state.pool
    async with pool.acquire() as connection, connection.transaction():
        observed_count = await connection.fetchval(
            "SELECT like_count FROM restaurants WHERE id = $1", restaurant_id
        )
        if observed_count is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="restaurante nao encontrado",
            )
        if (
            await connection.fetchval(
                "SELECT id FROM users WHERE id = $1", payload.user_id
            )
        ) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="usuario nao encontrado",
            )

        like_id = await connection.fetchval(
            """
            INSERT INTO likes (user_id, restaurant_id)
            VALUES ($1, $2)
            ON CONFLICT (user_id, restaurant_id) DO NOTHING
            RETURNING id
            """,
            payload.user_id,
            restaurant_id,
        )
        if like_id is None:
            current_count = await connection.fetchval(
                "SELECT like_count FROM restaurants WHERE id = $1", restaurant_id
            )
            return UnsafeLikeResponse(created=False, like_count=int(current_count))

        if settings.unsafe_demo_expected_users > 0:
            async with app.state.arrival_lock:
                app.state.arrival_count += 1
                if app.state.arrival_count >= settings.unsafe_demo_expected_users:
                    app.state.arrival_barrier.set()
            try:
                await asyncio.wait_for(app.state.arrival_barrier.wait(), timeout=5)
            except TimeoutError:
                # Uma quantidade diferente de usuários continua insegura
                # por causa da pausa abaixo.
                pass
        await asyncio.sleep(0.1)
        await connection.execute(
            "UPDATE restaurants SET like_count = $1 WHERE id = $2",
            int(observed_count) + 1,
            restaurant_id,
        )
        return UnsafeLikeResponse(created=True, like_count=int(observed_count) + 1)


@app.post("/restaurants/{restaurant_id}/reset", status_code=status.HTTP_204_NO_CONTENT)
async def reset_demo_restaurant(restaurant_id: int) -> None:
    """Reinicia somente o restaurante de teste selecionado para a demonstração."""
    pool: asyncpg.Pool = app.state.pool
    async with pool.acquire() as connection, connection.transaction():
        exists = await connection.fetchval(
            "SELECT id FROM restaurants WHERE id = $1 FOR UPDATE", restaurant_id
        )
        if exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="restaurante nao encontrado",
            )
        await connection.execute(
            "DELETE FROM likes WHERE restaurant_id = $1", restaurant_id
        )
        await connection.execute(
            "UPDATE restaurants SET like_count = 0 WHERE id = $1", restaurant_id
        )
    async with app.state.arrival_lock:
        app.state.arrival_count = 0
        app.state.arrival_barrier = asyncio.Event()
