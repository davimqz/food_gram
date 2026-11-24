"""Independent service lifecycles; reconnect without discarding outbox events."""

import asyncio
import logging
import os
import socket
from typing import Literal

import aio_pika
from redis.asyncio import Redis

from app.config import settings
from app.worker import rabbitmq, recommendations
from app.worker.outbox import publish_pending

logger = logging.getLogger(__name__)
Role = Literal["publisher", "consumer"]


def connection_name(role: Role) -> str:
    return f"foodgram-{role}-{socket.gethostname()}-{os.getpid()}"


async def rabbitmq_session(role: Role) -> None:
    connection = await aio_pika.connect(
        settings.rabbitmq_url,
        timeout=10,
        client_properties={"connection_name": connection_name(role)},
    )
    async with connection:
        channel = await connection.channel(
            publisher_confirms=True, on_return_raises=True
        )
        queue = await rabbitmq.declare_queues(channel)
        if role == "publisher":

            async def publish(fields: dict[str, str]) -> None:
                await rabbitmq.publish_event(channel, fields)

            while True:
                if connection.is_closed:
                    raise ConnectionError("RabbitMQ publisher disconnected")
                if await publish_pending(publish) == 0:
                    await asyncio.sleep(0.5)
        else:
            # One in-flight job per consumer: the global DB lock serializes ranking
            # writes, while each job may split CPU scoring across child processes.
            await channel.set_qos(prefetch_count=1)
            async with queue.iterator(no_ack=False) as messages:
                async for message in messages:
                    await rabbitmq.handle_message(channel, message)
            raise ConnectionError("RabbitMQ consumer stopped")


async def redis_session(role: Role) -> None:
    redis: Redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        if role == "publisher":
            await recommendations.relay_forever(redis)
        else:
            await recommendations.consume_forever(redis)
    finally:
        await redis.aclose()


async def run_service(role: Role) -> None:
    logging.basicConfig(level=logging.INFO)
    try:
        while True:
            try:
                logger.info(
                    "starting role=%s broker=%s", role, settings.recommendation_broker
                )
                if settings.recommendation_broker == "rabbitmq":
                    await rabbitmq_session(role)
                else:
                    await redis_session(role)
            except Exception:
                logger.exception("service failed role=%s; reconnecting", role)
                await asyncio.sleep(settings.recommendation_reconnect_delay)
    finally:
        recommendations.shutdown_recommendation_executor()
