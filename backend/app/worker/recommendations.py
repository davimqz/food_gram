import asyncio
import logging
import os
import socket
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, cast

from redis.asyncio import Redis
from redis.exceptions import ResponseError
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import SessionLocal
from app.models import OutboxEvent, ProcessedJob
from app.recommendations.engine import recompute_all_recommendations

logger = logging.getLogger(__name__)
RECOMMENDATION_LOCK_ID = 7_101_907


async def relay_once(redis: Redis, batch_size: int = 100) -> int:
    async with SessionLocal() as session, session.begin():
        events = list(
            (
                await session.execute(
                    select(OutboxEvent)
                    .where(OutboxEvent.published_at.is_(None))
                    .order_by(OutboxEvent.id)
                    .limit(batch_size)
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )
        for event in events:
            await redis.xadd(
                settings.recommendation_stream,
                {
                    "job_id": f"{event.event_type}:{event.id}",
                    "event_id": str(event.id),
                    "event_type": event.event_type,
                    "attempt": "0",
                },
            )
            event.published_at = datetime.now(UTC)
        return len(events)


async def process_job_in_session(session: AsyncSession, job_id: str) -> bool:
    # Até quatro jobs podem estar em andamento, mas a substituição completa da tabela
    # não pode se sobrepor com segurança. O lock transacional do PostgreSQL serializa
    # a etapa de recálculo e commit.
    await session.execute(
        text("SELECT pg_advisory_xact_lock(:lock_id)"),
        {"lock_id": RECOMMENDATION_LOCK_ID},
    )
    claimed = (
        await session.execute(
            insert(ProcessedJob)
            .values(job_id=job_id)
            .on_conflict_do_nothing(index_elements=[ProcessedJob.job_id])
            .returning(ProcessedJob.job_id)
        )
    ).scalar_one_or_none()
    if claimed is None:
        return False
    await recompute_all_recommendations(session)
    return True


async def process_job(job_id: str) -> bool:
    async with SessionLocal() as session, session.begin():
        return await process_job_in_session(session, job_id)


async def handle_message(
    redis: Redis, message_id: str, fields: Mapping[str, str]
) -> None:
    job_id = fields["job_id"]
    try:
        await process_job(job_id)
    except Exception as exc:
        attempt = int(fields.get("attempt", "0")) + 1
        retry_fields = dict(fields)
        retry_fields["attempt"] = str(attempt)
        retry_fields["last_error"] = type(exc).__name__[:120]
        destination = (
            settings.recommendation_dead_letter_stream
            if attempt >= settings.recommendation_max_retries
            else settings.recommendation_stream
        )
        # O redis-py tipa o dicionário mutável com uma união ampla de escalares;
        # em tempo de execução, este payload é intencionalmente limitado a strings.
        await redis.xadd(destination, cast(Any, retry_fields))
        await redis.xack(
            settings.recommendation_stream,
            settings.recommendation_consumer_group,
            message_id,
        )
        logger.exception(
            "recommendation job failed job_id=%s attempt=%s destination=%s",
            job_id,
            attempt,
            destination,
        )
        return

    await redis.xack(
        settings.recommendation_stream,
        settings.recommendation_consumer_group,
        message_id,
    )


async def ensure_consumer_group(redis: Redis) -> None:
    try:
        await redis.xgroup_create(
            settings.recommendation_stream,
            settings.recommendation_consumer_group,
            id="0",
            mkstream=True,
        )
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def _reclaim_stale(redis: Redis, consumer: str) -> list[tuple[str, Any]]:
    result = await redis.xautoclaim(
        settings.recommendation_stream,
        settings.recommendation_consumer_group,
        consumer,
        min_idle_time=60_000,
        start_id="0-0",
        count=settings.recommendation_worker_concurrency,
    )
    return list(result[1])


async def consumer_once(redis: Redis, consumer: str) -> int:
    messages = await _reclaim_stale(redis, consumer)
    if not messages:
        streams = await redis.xreadgroup(
            settings.recommendation_consumer_group,
            consumer,
            {settings.recommendation_stream: ">"},
            count=settings.recommendation_worker_concurrency,
            block=1_000,
        )
        messages = list(streams[0][1]) if streams else []
    await asyncio.gather(
        *(handle_message(redis, message_id, fields) for message_id, fields in messages)
    )
    return len(messages)


async def relay_forever(redis: Redis) -> None:
    while True:
        published = await relay_once(redis)
        if published == 0:
            await asyncio.sleep(0.5)


async def consume_forever(redis: Redis) -> None:
    await ensure_consumer_group(redis)
    consumer = f"{socket.gethostname()}-{os.getpid()}"
    while True:
        await consumer_once(redis, consumer)


async def run() -> None:
    logging.basicConfig(level=logging.INFO)
    redis: Redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        await asyncio.gather(relay_forever(redis), consume_forever(redis))
    finally:
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(run())
