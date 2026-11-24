"""Real broker + PostgreSQL tests; opt in with TEST_RABBITMQ=1 and a fresh test DB."""

import json
import os
from uuid import uuid4

import aio_pika
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import OutboxEvent, ProcessedJob, Recommendation, RecommendationRun
from app.worker import rabbitmq
from app.worker.outbox import publish_pending

pytestmark = pytest.mark.skipif(
    os.environ.get("TEST_RABBITMQ") != "1",
    reason="requires RabbitMQ and a dedicated test DB",
)


@pytest_asyncio.fixture
async def broker(monkeypatch):
    if not settings.postgres_db.endswith("_test"):
        pytest.fail(
            "POSTGRES_DB must end with _test; never use the application database"
        )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    name = f"foodgram.test.{uuid4().hex}"
    monkeypatch.setattr(settings, "recommendation_queue", name)
    monkeypatch.setattr(settings, "recommendation_dead_letter_queue", f"{name}.dead")
    monkeypatch.setattr(settings, "recommendation_process_count", 1)
    connection = await aio_pika.connect(settings.rabbitmq_url)
    try:
        channel = await connection.channel(
            publisher_confirms=True, on_return_raises=True
        )
        queue = await rabbitmq.declare_queues(channel)
        yield connection, channel, queue
    finally:
        if not connection.is_closed:
            cleanup = await connection.channel()
            await cleanup.queue_delete(name)
            await cleanup.queue_delete(f"{name}.dead")
            await connection.close()
        await engine.dispose()


async def seeded_review():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        user = await client.post(
            "/users",
            json={
                "username": "broker_user",
                "email": "broker@test.com",
                "display_name": "Broker",
            },
        )
        assert user.status_code == 201
        ids = []
        for name in ("Visited", "Candidate"):
            response = await client.post(
                "/restaurants",
                json={
                    "name": name,
                    "cuisine": "regional",
                    "price_range": 2,
                    "address": "Test",
                },
            )
            assert response.status_code == 201
            ids.append(response.json()["id"])
        response = await client.post(
            "/reviews",
            json={"user_id": user.json()["id"], "restaurant_id": ids[0], "rating": 5},
        )
        assert response.status_code == 201
    async with SessionLocal() as session:
        event = (await session.execute(select(OutboxEvent))).scalar_one()
        return user.json()["id"], ids[1], event.id


async def get_message(queue):
    return await queue.get(timeout=10, fail=True)


async def test_backlog_reconnect_and_duplicate_have_one_effect(broker):
    connection, channel, queue = broker
    user_id, candidate_id, event_id = await seeded_review()

    async def publish(fields):
        await rabbitmq.publish_event(channel, fields)

    assert await publish_pending(publish) == 1
    assert await publish_pending(publish) == 0
    # No consumer was running: the durable queue must retain the event.
    assert (
        await channel.declare_queue(queue.name, passive=True)
    ).declaration_result.message_count == 1
    await channel.close()
    channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
    queue = await rabbitmq.declare_queues(channel)
    message = await get_message(queue)
    body = message.body
    await rabbitmq.handle_message(channel, message)
    async with SessionLocal() as session:
        generated_at = (await session.get(RecommendationRun, user_id)).generated_at
    # Simulate a relay crash after broker confirm but before the outbox commit.
    await rabbitmq.publish_event(channel, json.loads(body))
    await rabbitmq.handle_message(channel, await get_message(queue))
    async with SessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(ProcessedJob)) == 1
        assert (
            await session.get(RecommendationRun, user_id)
        ).generated_at == generated_at
        assert (await session.get(OutboxEvent, event_id)).published_at is not None
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        body = (await client.get(f"/recommendations?user_id={user_id}")).json()
        assert body["status"] == "ready"
        assert [item["restaurant"]["id"] for item in body["items"]] == [candidate_id]


async def test_older_event_processed_last_recomputes_current_state(broker):
    _, channel, queue = broker
    user_id, _, first_event_id = await seeded_review()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        restaurant = await client.post(
            "/restaurants",
            json={
                "name": "Second visited",
                "cuisine": "regional",
                "price_range": 2,
                "address": "Test",
            },
        )
        response = await client.post(
            "/reviews",
            json={
                "user_id": user_id,
                "restaurant_id": restaurant.json()["id"],
                "rating": 4,
            },
        )
        assert response.status_code == 201

    async with SessionLocal() as session:
        event_ids = list(
            (
                await session.execute(select(OutboxEvent.id).order_by(OutboxEvent.id))
            ).scalars()
        )
    assert event_ids[0] == first_event_id
    later_event_id = event_ids[1]

    def event(event_id):
        return {
            "schema_version": "1",
            "event_id": str(event_id),
            "event_type": "review.created",
            "job_id": f"review.created:{event_id}",
            "attempt": "0",
        }

    await rabbitmq.publish_event(channel, event(later_event_id))
    await rabbitmq.handle_message(channel, await get_message(queue))
    async with SessionLocal() as session:
        after_newer = list(
            (
                await session.execute(
                    select(
                        Recommendation.user_id,
                        Recommendation.restaurant_id,
                        Recommendation.total_score,
                    ).order_by(Recommendation.user_id, Recommendation.restaurant_id)
                )
            ).all()
        )

    await rabbitmq.publish_event(channel, event(first_event_id))
    await rabbitmq.handle_message(channel, await get_message(queue))
    async with SessionLocal() as session:
        after_older = list(
            (
                await session.execute(
                    select(
                        Recommendation.user_id,
                        Recommendation.restaurant_id,
                        Recommendation.total_score,
                    ).order_by(Recommendation.user_id, Recommendation.restaurant_id)
                )
            ).all()
        )
        processed = await session.scalar(select(func.count()).select_from(ProcessedJob))

    assert after_older == after_newer
    assert processed == 2


async def test_unacked_delivery_returns_after_channel_closes(broker):
    connection, channel, queue = broker
    await seeded_review()

    async def publish(fields):
        await rabbitmq.publish_event(channel, fields)

    await publish_pending(publish)
    message = await get_message(queue)
    assert message.redelivered is False
    await channel.close()
    channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
    queue = await rabbitmq.declare_queues(channel)
    redelivered = await get_message(queue)
    assert redelivered.redelivered is True
    await rabbitmq.handle_message(channel, redelivered)
    async with SessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(ProcessedJob)) == 1


async def test_relay_rolls_back_on_publish_failure_then_recovers(broker):
    _, channel, queue = broker
    _, _, event_id = await seeded_review()

    async def fail(fields):
        # Broker accepted the message, but the relay crashes before the DB commit.
        await rabbitmq.publish_event(channel, fields)
        raise ConnectionError("relay crashed after broker confirm")

    with pytest.raises(ConnectionError):
        await publish_pending(fail)
    async with SessionLocal() as session:
        assert (await session.get(OutboxEvent, event_id)).published_at is None

    async def publish(fields):
        await rabbitmq.publish_event(channel, fields)

    assert await publish_pending(publish) == 1
    for _ in range(2):
        await rabbitmq.handle_message(channel, await get_message(queue))
    async with SessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(ProcessedJob)) == 1


async def test_unroutable_message_keeps_outbox_pending(broker):
    _, channel, _ = broker
    _, _, event_id = await seeded_review()

    async def publish(fields):
        await rabbitmq.publish_event(channel, fields, f"missing.{uuid4().hex}")

    with pytest.raises(aio_pika.exceptions.DeliveryError):
        await publish_pending(publish)
    async with SessionLocal() as session:
        assert (await session.get(OutboxEvent, event_id)).published_at is None


async def test_retry_limit_and_malformed_message_use_durable_dlq(broker, monkeypatch):
    _, channel, queue = broker
    _, _, event_id = await seeded_review()

    async def fail(_job_id):
        raise RuntimeError("injected failure")

    monkeypatch.setattr(rabbitmq, "process_job", fail)
    monkeypatch.setattr(settings, "recommendation_max_retries", 2)
    await rabbitmq.publish_event(
        channel,
        {
            "schema_version": "1",
            "event_id": str(event_id),
            "event_type": "review.created",
            "job_id": f"review.created:{event_id}",
            "attempt": "0",
        },
    )
    for _ in range(2):
        await rabbitmq.handle_message(channel, await get_message(queue))
    dead = await channel.declare_queue(
        settings.recommendation_dead_letter_queue, durable=True
    )
    message = await get_message(dead)
    assert json.loads(message.body)["attempt"] == "2"
    await message.ack()
    await rabbitmq.publish_body(channel, b"bad-json", queue.name)
    await rabbitmq.handle_message(channel, await get_message(queue))
    message = await get_message(dead)
    assert message.body == b"bad-json"
    await message.ack()
