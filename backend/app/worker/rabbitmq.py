"""Confirmed persistent messages, manual ACKs and bounded application retries."""

import asyncio
import json
import logging
import os
import socket
import time
from collections.abc import Mapping
from typing import Literal

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractIncomingMessage, AbstractQueue
from pamqp.commands import Basic

from app.config import settings
from app.worker.recommendations import process_job

logger = logging.getLogger(__name__)


def worker_id() -> str:
    return f"{socket.gethostname()}-{os.getpid()}"


async def fault_demo_hold(
    point: Literal["before_process", "after_commit_before_ack"], job_id: str
) -> None:
    if settings.recommendation_fault_demo_mode != point:
        return
    seconds = settings.recommendation_fault_demo_seconds
    if seconds <= 0:
        return
    logger.warning(
        "event=fault_hold point=%s job_id=%s worker_id=%s seconds=%.3f",
        point,
        job_id,
        worker_id(),
        seconds,
    )
    await asyncio.sleep(seconds)


async def declare_queues(channel: AbstractChannel) -> AbstractQueue:
    await channel.declare_queue(settings.recommendation_dead_letter_queue, durable=True)
    return await channel.declare_queue(settings.recommendation_queue, durable=True)


async def publish_body(
    channel: AbstractChannel,
    body: bytes,
    destination: str,
    *,
    message_id: str | None = None,
    error: str | None = None,
) -> None:
    confirmation = await channel.default_exchange.publish(
        aio_pika.Message(
            body=body,
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=message_id,
            headers={"last_error": error} if error else None,
        ),
        routing_key=destination,
        mandatory=True,
        timeout=settings.recommendation_publish_timeout,
    )
    if not isinstance(confirmation, Basic.Ack):
        raise RuntimeError("RabbitMQ did not confirm the publication")


async def publish_event(
    channel: AbstractChannel, fields: Mapping[str, str], destination: str | None = None
) -> None:
    await publish_body(
        channel,
        json.dumps(dict(fields)).encode("utf-8"),
        destination or settings.recommendation_queue,
        message_id=fields["job_id"],
    )


def decode_event(body: bytes) -> dict[str, str]:
    fields = json.loads(body)
    if not isinstance(fields, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in fields.items()
    ):
        raise ValueError("event must be an object of strings")
    if fields.get("schema_version") != "1":
        raise ValueError("unsupported schema_version")
    if fields.get("event_type") != "review.created":
        raise ValueError("unsupported event_type")
    event_id = fields.get("event_id", "")
    if not event_id.isascii() or not event_id.isdecimal() or int(event_id) < 1:
        raise ValueError("invalid event_id")
    if fields.get("job_id") != f"review.created:{event_id}":
        raise ValueError("job_id must identify the outbox event")
    attempt = fields.get("attempt", "")
    if len(attempt) > 10 or not attempt.isascii() or not attempt.isdecimal():
        raise ValueError("invalid attempt")
    return dict(fields)


async def handle_message(
    channel: AbstractChannel, message: AbstractIncomingMessage
) -> None:
    try:
        fields = decode_event(message.body)
    except (ValueError, UnicodeError):
        # Keep the original body for diagnosis. Never ACK before the DLQ confirm.
        await publish_body(
            channel,
            message.body,
            settings.recommendation_dead_letter_queue,
            message_id=message.message_id,
            error="invalid_event",
        )
        await message.ack()
        logger.warning("invalid recommendation event sent to dead-letter queue")
        return

    job_id = fields["job_id"]
    redelivered = bool(getattr(message, "redelivered", False))
    started = time.perf_counter()
    logger.info(
        "event=job_received job_id=%s worker_id=%s attempt=%s redelivered=%s",
        job_id,
        worker_id(),
        fields["attempt"],
        redelivered,
    )
    await fault_demo_hold("before_process", job_id)
    logger.info(
        "event=job_processing_started job_id=%s worker_id=%s redelivered=%s",
        job_id,
        worker_id(),
        redelivered,
    )

    try:
        processed = await process_job(job_id)
    except Exception as exc:
        attempt = int(fields["attempt"]) + 1
        fields["attempt"] = str(attempt)
        fields["last_error"] = type(exc).__name__[:120]
        destination = (
            settings.recommendation_dead_letter_queue
            if attempt >= settings.recommendation_max_retries
            else settings.recommendation_queue
        )
        # If confirmation fails, let the connection close without ACK. RabbitMQ
        # redelivers the original. Duplicates are safe through processed_jobs.
        await publish_event(channel, fields, destination)
        await message.ack()
        logger.exception(
            "event=job_failed job_id=%s worker_id=%s attempt=%s destination=%s "
            "duration_ms=%.3f",
            job_id,
            worker_id(),
            attempt,
            destination,
            (time.perf_counter() - started) * 1000,
        )
        return

    # process_job commits both the result and its idempotency key before returning.
    duration_ms = (time.perf_counter() - started) * 1000
    logger.info(
        "event=job_committed job_id=%s worker_id=%s processed=%s "
        "redelivered=%s duration_ms=%.3f",
        job_id,
        worker_id(),
        processed,
        redelivered,
        duration_ms,
    )
    if processed:
        await fault_demo_hold("after_commit_before_ack", job_id)
    await message.ack()
    logger.info(
        "event=job_acked job_id=%s worker_id=%s processed=%s redelivered=%s "
        "duration_ms=%.3f",
        job_id,
        worker_id(),
        processed,
        redelivered,
        (time.perf_counter() - started) * 1000,
    )
