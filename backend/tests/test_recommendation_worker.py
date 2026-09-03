from app.config import settings
from app.worker import recommendations as worker


class FakeRedis:
    def __init__(self):
        self.added: list[tuple[str, dict[str, str]]] = []
        self.acked: list[tuple[str, str, str]] = []

    async def xadd(self, stream: str, fields: dict[str, str]):
        self.added.append((stream, fields))

    async def xack(self, stream: str, group: str, message_id: str):
        self.acked.append((stream, group, message_id))


async def test_failed_job_is_retried_and_acknowledged(monkeypatch):
    async def fail(_job_id: str):
        raise RuntimeError("transient")

    monkeypatch.setattr(worker, "process_job", fail)
    redis = FakeRedis()
    await worker.handle_message(
        redis,  # type: ignore[arg-type]
        "1-0",
        {"job_id": "review.created:1", "event_id": "1", "attempt": "0"},
    )
    assert redis.added[0][0] == settings.recommendation_stream
    assert redis.added[0][1]["attempt"] == "1"
    assert redis.acked[0][2] == "1-0"


async def test_fifth_failure_goes_to_dead_letter(monkeypatch):
    async def fail(_job_id: str):
        raise RuntimeError("permanent")

    monkeypatch.setattr(worker, "process_job", fail)
    redis = FakeRedis()
    await worker.handle_message(
        redis,  # type: ignore[arg-type]
        "2-0",
        {"job_id": "review.created:2", "event_id": "2", "attempt": "4"},
    )
    assert redis.added[0][0] == settings.recommendation_dead_letter_stream
    assert redis.added[0][1]["attempt"] == "5"
    assert redis.acked[0][2] == "2-0"
