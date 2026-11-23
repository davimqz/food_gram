"""Confirmed persistent messages, manual ACKs and bounded application retries."""

import json
import logging
from collections.abc import Mapping

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractIncomingMessage, AbstractQueue
from pamqp.commands import Basic

from app.config import settings
from app.worker.recommendations import process_job

logger = logging.getLogger(__name__)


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

    try:
        processed = await process_job(fields["job_id"])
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
            "job failed job_id=%s attempt=%s destination=%s",
            fields["job_id"],
            attempt,
            destination,
        )
        return

    # process_job commits both the result and its idempotency key before returning.
    await message.ack()
    logger.info("job committed job_id=%s processed=%s", fields["job_id"], processed)
