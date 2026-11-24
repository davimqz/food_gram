"""Broker-independent relay. Publication must complete before the DB commit."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sqlalchemy import select

from app.database import SessionLocal
from app.models import OutboxEvent

Publisher = Callable[[dict[str, str]], Awaitable[None]]


async def publish_pending(publish: Publisher, batch_size: int = 100) -> int:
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
            ).scalars()
        )
        for event in events:
            await publish(
                {
                    "schema_version": "1",
                    "job_id": f"{event.event_type}:{event.id}",
                    "event_id": str(event.id),
                    "event_type": event.event_type,
                    "attempt": "0",
                }
            )
            event.published_at = datetime.now(UTC)
        return len(events)
