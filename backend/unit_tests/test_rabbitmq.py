import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import aio_pika
import pytest
from pamqp.commands import Basic

from app.config import settings
from app.worker import outbox, rabbitmq, runtime


def event(**changes):
    return {
        "schema_version": "1",
        "event_type": "review.created",
        "event_id": "12",
        "job_id": "review.created:12",
        "attempt": "0",
        **changes,
    }


def delivery(body=None):
    return SimpleNamespace(
        body=json.dumps(event()).encode() if body is None else body,
        message_id="review.created:12",
        redelivered=False,
        ack=AsyncMock(),
    )


def channel():
    return SimpleNamespace(
        default_exchange=SimpleNamespace(publish=AsyncMock(return_value=Basic.Ack()))
    )


@pytest.mark.parametrize(
    "body",
    [
        b"not-json",
        b"[]",
        b'{"attempt": 0}',
        b"\xff",
        json.dumps(event(schema_version="2")).encode(),
        json.dumps(event(event_type="other")).encode(),
        json.dumps(event(event_id="0")).encode(),
        json.dumps(event(job_id="review.created:99")).encode(),
        json.dumps(event(attempt="-1")).encode(),
        json.dumps(event(attempt="9" * 5000)).encode(),
    ],
)
def test_invalid_event_rejected(body):
    with pytest.raises((ValueError, UnicodeError)):
        rabbitmq.decode_event(body)


def test_event_roundtrip():
    assert rabbitmq.decode_event(json.dumps(event()).encode()) == event()


async def test_publication_is_persistent_mandatory_and_confirmed():
    ch = channel()
    await rabbitmq.publish_event(ch, event())
    args, kwargs = ch.default_exchange.publish.call_args
    assert args[0].delivery_mode == aio_pika.DeliveryMode.PERSISTENT
    assert args[0].message_id == "review.created:12"
    assert json.loads(args[0].body) == event()
    assert kwargs["mandatory"] is True
    assert kwargs["routing_key"] == settings.recommendation_queue
    assert kwargs["timeout"] == settings.recommendation_publish_timeout


@pytest.mark.parametrize("confirmation", [None, Basic.Nack(), Basic.Reject()])
async def test_negative_or_missing_confirmation_fails(confirmation):
    ch = channel()
    ch.default_exchange.publish.return_value = confirmation
    with pytest.raises(RuntimeError):
        await rabbitmq.publish_event(ch, event())


@pytest.mark.parametrize("processed", [True, False])
async def test_ack_happens_only_after_commit_including_duplicates(
    monkeypatch, processed
):
    msg = delivery()

    async def process(job_id):
        assert job_id == "review.created:12"
        msg.ack.assert_not_awaited()
        return processed

    monkeypatch.setattr(rabbitmq, "process_job", process)
    ch = channel()
    await rabbitmq.handle_message(ch, msg)
    msg.ack.assert_awaited_once()
    ch.default_exchange.publish.assert_not_awaited()


async def test_fault_demo_is_disabled_by_default(monkeypatch):
    monkeypatch.setattr(settings, "recommendation_fault_demo_mode", "none")
    monkeypatch.setattr(settings, "recommendation_fault_demo_seconds", 10.0)
    sleep = AsyncMock()
    monkeypatch.setattr(rabbitmq.asyncio, "sleep", sleep)
    monkeypatch.setattr(rabbitmq, "process_job", AsyncMock(return_value=True))
    msg = delivery()

    await rabbitmq.handle_message(channel(), msg)

    sleep.assert_not_awaited()
    msg.ack.assert_awaited_once()


async def test_structured_lifecycle_logs_include_identity_and_redelivery(
    monkeypatch, caplog
):
    monkeypatch.setattr(settings, "recommendation_fault_demo_mode", "none")
    monkeypatch.setattr(rabbitmq, "process_job", AsyncMock(return_value=True))
    monkeypatch.setattr(rabbitmq, "worker_id", lambda: "worker-test-123")
    msg = delivery()
    msg.redelivered = True

    with caplog.at_level("INFO", logger=rabbitmq.__name__):
        await rabbitmq.handle_message(channel(), msg)

    lifecycle = "\n".join(caplog.messages)
    assert (
        "event=job_received job_id=review.created:12 "
        "worker_id=worker-test-123 attempt=0 redelivered=True"
    ) in lifecycle
    assert (
        "event=job_processing_started job_id=review.created:12 "
        "worker_id=worker-test-123 redelivered=True"
    ) in lifecycle
    assert "event=job_committed job_id=review.created:12" in lifecycle
    assert "processed=True redelivered=True" in lifecycle
    assert "event=job_acked job_id=review.created:12" in lifecycle


async def test_before_process_fault_hold_precedes_commit(monkeypatch):
    monkeypatch.setattr(settings, "recommendation_fault_demo_mode", "before_process")
    monkeypatch.setattr(settings, "recommendation_fault_demo_seconds", 3.0)
    order = []

    async def sleep(seconds):
        order.append(("hold", seconds))

    async def process(job_id):
        order.append(("process", job_id))
        return True

    monkeypatch.setattr(rabbitmq.asyncio, "sleep", sleep)
    monkeypatch.setattr(rabbitmq, "process_job", process)
    msg = delivery()

    await rabbitmq.handle_message(channel(), msg)

    assert order == [("hold", 3.0), ("process", "review.created:12")]
    msg.ack.assert_awaited_once()


async def test_after_commit_fault_hold_precedes_ack(monkeypatch):
    monkeypatch.setattr(
        settings, "recommendation_fault_demo_mode", "after_commit_before_ack"
    )
    monkeypatch.setattr(settings, "recommendation_fault_demo_seconds", 4.0)
    msg = delivery()
    order = []

    async def process(job_id):
        order.append(("commit", job_id))
        return True

    async def sleep(seconds):
        msg.ack.assert_not_awaited()
        order.append(("hold", seconds))

    monkeypatch.setattr(rabbitmq, "process_job", process)
    monkeypatch.setattr(rabbitmq.asyncio, "sleep", sleep)

    await rabbitmq.handle_message(channel(), msg)

    assert order == [("commit", "review.created:12"), ("hold", 4.0)]
    msg.ack.assert_awaited_once()


def test_connection_name_identifies_role_host_and_process(monkeypatch):
    monkeypatch.setattr(runtime.socket, "gethostname", lambda: "worker-host")
    monkeypatch.setattr(runtime.os, "getpid", lambda: 4321)
    assert runtime.connection_name("consumer") == "foodgram-consumer-worker-host-4321"


@pytest.mark.parametrize("attempt,dead", [("0", False), ("4", True)])
async def test_failure_republished_before_ack(monkeypatch, attempt, dead):
    monkeypatch.setattr(settings, "recommendation_max_retries", 5)
    monkeypatch.setattr(rabbitmq, "process_job", AsyncMock(side_effect=RuntimeError))
    msg = delivery(json.dumps(event(attempt=attempt)).encode())
    ch = channel()

    async def confirm(*args, **kwargs):
        msg.ack.assert_not_awaited()
        assert json.loads(args[0].body)["attempt"] == str(int(attempt) + 1)
        expected = (
            settings.recommendation_dead_letter_queue
            if dead
            else settings.recommendation_queue
        )
        assert kwargs["routing_key"] == expected
        return Basic.Ack()

    ch.default_exchange.publish.side_effect = confirm
    await rabbitmq.handle_message(ch, msg)
    msg.ack.assert_awaited_once()


async def test_failed_retry_publication_never_acks(monkeypatch):
    monkeypatch.setattr(rabbitmq, "process_job", AsyncMock(side_effect=RuntimeError))
    msg = delivery()
    ch = channel()
    ch.default_exchange.publish.side_effect = ConnectionError
    with pytest.raises(ConnectionError):
        await rabbitmq.handle_message(ch, msg)
    msg.ack.assert_not_awaited()


async def test_invalid_message_retained_in_dlq(monkeypatch):
    process = AsyncMock()
    monkeypatch.setattr(rabbitmq, "process_job", process)
    msg = delivery(b"invalid-json")
    ch = channel()
    await rabbitmq.handle_message(ch, msg)
    args, kwargs = ch.default_exchange.publish.call_args
    assert args[0].body == b"invalid-json"
    assert kwargs["routing_key"] == settings.recommendation_dead_letter_queue
    msg.ack.assert_awaited_once()
    process.assert_not_awaited()


async def test_invalid_message_not_acked_if_dlq_unavailable():
    msg = delivery(b"invalid-json")
    ch = channel()
    ch.default_exchange.publish.side_effect = ConnectionError
    with pytest.raises(ConnectionError):
        await rabbitmq.handle_message(ch, msg)
    msg.ack.assert_not_awaited()


async def test_cancellation_leaves_message_unacknowledged(monkeypatch):
    monkeypatch.setattr(
        rabbitmq, "process_job", AsyncMock(side_effect=asyncio.CancelledError)
    )
    msg = delivery()
    with pytest.raises(asyncio.CancelledError):
        await rabbitmq.handle_message(channel(), msg)
    msg.ack.assert_not_awaited()


async def test_durable_topology():
    ch = SimpleNamespace(declare_queue=AsyncMock())
    await rabbitmq.declare_queues(ch)
    assert ch.declare_queue.await_count == 2
    assert all(call.kwargs["durable"] for call in ch.declare_queue.call_args_list)


async def test_outbox_marks_sent_only_after_confirmation(monkeypatch):
    stored = SimpleNamespace(id=12, event_type="review.created", published_at=None)
    session = AsyncMock()
    session.begin = MagicMock(return_value=AsyncMock())
    session.execute.return_value = MagicMock()
    session.execute.return_value.scalars.return_value = [stored]
    factory = MagicMock(return_value=AsyncMock())
    factory.return_value.__aenter__.return_value = session
    monkeypatch.setattr(outbox, "SessionLocal", factory)

    async def confirm(fields):
        assert stored.published_at is None
        assert fields == event()

    assert await outbox.publish_pending(confirm) == 1
    assert stored.published_at is not None


async def test_outbox_confirmation_failure_keeps_event_pending(monkeypatch):
    stored = SimpleNamespace(id=12, event_type="review.created", published_at=None)
    session = AsyncMock()
    session.begin = MagicMock(return_value=AsyncMock())
    session.execute.return_value = MagicMock()
    session.execute.return_value.scalars.return_value = [stored]
    factory = MagicMock(return_value=AsyncMock())
    factory.return_value.__aenter__.return_value = session
    monkeypatch.setattr(outbox, "SessionLocal", factory)
    with pytest.raises(ConnectionError):
        await outbox.publish_pending(AsyncMock(side_effect=ConnectionError))
    assert stored.published_at is None
    assert session.begin.return_value.__aexit__.call_args.args[0] is ConnectionError


async def test_service_reconnects_after_failure_and_allows_cancellation(monkeypatch):
    monkeypatch.setattr(settings, "recommendation_broker", "rabbitmq")
    session = AsyncMock(side_effect=[ConnectionError, asyncio.CancelledError])
    monkeypatch.setattr(runtime, "rabbitmq_session", session)
    sleep = AsyncMock()
    monkeypatch.setattr(runtime.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await runtime.run_service("publisher")
    assert session.await_count == 2
    sleep.assert_awaited_once_with(settings.recommendation_reconnect_delay)
