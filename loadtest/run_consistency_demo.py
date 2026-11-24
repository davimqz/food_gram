"""Distributed consistency proof for reviews, likes, follows and recommendations."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from uuid import uuid4

import asyncpg
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database import SessionLocal
from app.recommendations.engine import (
    load_recommendation_snapshot,
    score_recommendations_from_snapshot,
)

BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000")
RABBITMQ_MANAGEMENT_URL = os.environ.get(
    "RABBITMQ_MANAGEMENT_URL", "http://127.0.0.1:15672"
)
RABBITMQ_USER = os.environ.get("RABBITMQ_USER", "foodgram")
RABBITMQ_PASSWORD = os.environ.get("RABBITMQ_PASSWORD", "foodgram")
QUEUE = os.environ.get("RECOMMENDATION_QUEUE", "foodgram.recommendations")
DEAD_QUEUE = os.environ.get(
    "RECOMMENDATION_DEAD_LETTER_QUEUE", "foodgram.recommendations.dead"
)
RATING_PATTERN = [4, 5, 4, 3, 2, 5, 4, 1, 2, 1, 3, 3, 3, 2, 3, 3, 2, 3, 3, 3]


async def database() -> asyncpg.Connection:
    return await asyncpg.connect(
        user=os.environ.get("POSTGRES_USER", "foodgram"),
        password=os.environ.get("POSTGRES_PASSWORD", "foodgram"),
        database=os.environ.get("POSTGRES_DB", "foodgram"),
        host=os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
    )


async def queue_state(client: httpx.AsyncClient, queue: str) -> dict[str, int]:
    encoded = httpx.URL(queue).raw_path.decode().replace("/", "%2F")
    response = await client.get(
        f"{RABBITMQ_MANAGEMENT_URL}/api/queues/%2F/{encoded}",
        auth=(RABBITMQ_USER, RABBITMQ_PASSWORD),
    )
    response.raise_for_status()
    body = response.json()
    return {
        "ready": int(body["messages_ready"]),
        "unacknowledged": int(body["messages_unacknowledged"]),
        "consumers": int(body["consumers"]),
    }


async def wait_for_drain(
    client: httpx.AsyncClient, event_ids: list[int], timeout: int
) -> dict[str, int]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        db = await database()
        try:
            pending = await db.fetchval(
                "SELECT count(*) FROM outbox_events WHERE id = ANY($1::int[]) "
                "AND published_at IS NULL",
                event_ids,
            )
            processed = await db.fetchval(
                "SELECT count(*) FROM processed_jobs WHERE job_id = ANY($1::text[])",
                [f"review.created:{event_id}" for event_id in event_ids],
            )
        finally:
            await db.close()
        main = await queue_state(client, QUEUE)
        dead = await queue_state(client, DEAD_QUEUE)
        if (
            pending == 0
            and processed == len(event_ids)
            and main["ready"] == 0
            and main["unacknowledged"] == 0
            and dead["ready"] == 0
            and dead["unacknowledged"] == 0
        ):
            return {
                "pending_outbox": int(pending),
                "processed_jobs": int(processed),
                "queue_ready": main["ready"],
                "queue_unacknowledged": main["unacknowledged"],
                "dead_letter": dead["ready"] + dead["unacknowledged"],
                "consumers": main["consumers"],
            }
        await asyncio.sleep(0.25)
    raise TimeoutError("outbox and RabbitMQ did not drain before the timeout")


async def cleanup(user_ids: list[int], restaurant_ids: list[int]) -> None:
    if not user_ids and not restaurant_ids:
        return
    db = await database()
    try:
        async with db.transaction():
            event_ids = await db.fetch(
                "SELECT id FROM outbox_events "
                "WHERE payload ->> 'user_id' = ANY($1::text[])",
                [str(user_id) for user_id in user_ids],
            )
            ids = [row["id"] for row in event_ids]
            if ids:
                await db.execute(
                    "DELETE FROM processed_jobs WHERE job_id = ANY($1::text[])",
                    [f"review.created:{event_id}" for event_id in ids],
                )
                await db.execute(
                    "DELETE FROM outbox_events WHERE id = ANY($1::int[])", ids
                )
            if restaurant_ids:
                await db.execute(
                    "DELETE FROM restaurants WHERE id = ANY($1::int[])", restaurant_ids
                )
            if user_ids:
                await db.execute(
                    "DELETE FROM users WHERE id = ANY($1::int[])", user_ids
                )
    finally:
        await db.close()


async def create_user(client: httpx.AsyncClient, token: str, index: int) -> int:
    response = await client.post(
        f"{BACKEND_URL}/users",
        json={
            "username": f"consistency_{token}_{index}",
            "email": f"consistency_{token}_{index}@test.com",
            "display_name": f"Consistency {index}",
            "home_neighborhood": ["Centro", "Norte", "Sul"][index % 3],
        },
    )
    response.raise_for_status()
    return int(response.json()["id"])


async def create_restaurant(client: httpx.AsyncClient, token: str, index: int) -> int:
    response = await client.post(
        f"{BACKEND_URL}/restaurants",
        json={
            "name": f"Consistency {token} {index}",
            "cuisine": "regional",
            "price_range": index % 4 + 1,
            "address": "Rua Consistência",
            "neighborhood": ["Centro", "Norte", "Sul"][index % 3],
        },
    )
    response.raise_for_status()
    return int(response.json()["id"])


async def run_once(users: int, timeout: int) -> dict[str, object]:
    token = uuid4().hex[:10]
    user_ids: list[int] = []
    restaurant_ids: list[int] = []
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            user_ids = list(
                await asyncio.gather(
                    *(create_user(client, token, index) for index in range(users))
                )
            )
            restaurant_ids = list(
                await asyncio.gather(
                    *(create_restaurant(client, token, index) for index in range(3))
                )
            )
            target = restaurant_ids[0]

            duplicate_likes = await asyncio.gather(
                *(
                    client.post(
                        f"{BACKEND_URL}/restaurants/{target}/like",
                        json={"user_id": user_ids[0]},
                    )
                    for _ in range(10)
                )
            )
            if sum(response.status_code == 201 for response in duplicate_likes) != 1:
                raise AssertionError("duplicate likes did not create exactly one row")
            distinct_likes = await asyncio.gather(
                *(
                    client.post(
                        f"{BACKEND_URL}/restaurants/{target}/like",
                        json={"user_id": user_id},
                    )
                    for user_id in user_ids[1:]
                )
            )
            if not all(response.status_code == 201 for response in distinct_likes):
                raise AssertionError("a distinct concurrent like failed")

            follows = await asyncio.gather(
                *(
                    client.post(
                        f"{BACKEND_URL}/follow",
                        json={"follower_id": user_ids[0], "followee_id": user_ids[1]},
                    )
                    for _ in range(10)
                )
            )
            if sum(response.status_code == 201 for response in follows) != 1:
                raise AssertionError("duplicate follows did not create exactly one row")

            ratings = [
                RATING_PATTERN[index % len(RATING_PATTERN)] for index in range(users)
            ]
            reviews = await asyncio.gather(
                *(
                    client.post(
                        f"{BACKEND_URL}/reviews",
                        json={
                            "user_id": user_id,
                            "restaurant_id": target,
                            "rating": rating,
                        },
                    )
                    for user_id, rating in zip(user_ids, ratings, strict=True)
                )
            )
            if not all(response.status_code == 201 for response in reviews):
                raise AssertionError("a concurrent review failed")

            db = await database()
            try:
                event_ids = [
                    row["id"]
                    for row in await db.fetch(
                        "SELECT id FROM outbox_events "
                        "WHERE payload ->> 'user_id' = ANY($1::text[]) ORDER BY id",
                        [str(user_id) for user_id in user_ids],
                    )
                ]
            finally:
                await db.close()
            if len(event_ids) != users:
                raise AssertionError("review/outbox event count mismatch")
            drain = await wait_for_drain(client, event_ids, timeout)

            async with SessionLocal() as session:
                snapshot = await load_recommendation_snapshot(session)
            expected = score_recommendations_from_snapshot(snapshot, user_ids[0])
            expected_rows = [
                (item.restaurant_id, item.total_score) for item in expected
            ]

            db = await database()
            try:
                aggregate = await db.fetchrow(
                    "SELECT rating_sum, rating_count, rating_avg, like_count "
                    "FROM restaurants WHERE id = $1",
                    target,
                )
                like_rows = await db.fetchval(
                    "SELECT count(*) FROM likes WHERE restaurant_id = $1", target
                )
                follow_rows = await db.fetchval(
                    "SELECT count(*) FROM follows "
                    "WHERE follower_id = $1 AND followee_id = $2",
                    user_ids[0],
                    user_ids[1],
                )
                review_rows = await db.fetchval(
                    "SELECT count(*) FROM reviews WHERE restaurant_id = $1", target
                )
                actual_rows = [
                    (row["restaurant_id"], float(row["total_score"]))
                    for row in await db.fetch(
                        "SELECT restaurant_id, total_score FROM recommendations "
                        "WHERE user_id = $1 ORDER BY total_score DESC, restaurant_id",
                        user_ids[0],
                    )
                ]
            finally:
                await db.close()

            expected_average = round(sum(ratings) / len(ratings), 2)
            invariants = {
                "like_rows": int(like_rows),
                "like_count": int(aggregate["like_count"]),
                "follow_rows": int(follow_rows),
                "review_rows": int(review_rows),
                "rating_sum": int(aggregate["rating_sum"]),
                "rating_count": int(aggregate["rating_count"]),
                "rating_avg": float(aggregate["rating_avg"]),
                **drain,
            }
            expected_invariants = {
                "like_rows": users,
                "like_count": users,
                "follow_rows": 1,
                "review_rows": users,
                "rating_sum": sum(ratings),
                "rating_count": users,
                "rating_avg": expected_average,
            }
            for key, expected_value in expected_invariants.items():
                if invariants[key] != expected_value:
                    raise AssertionError(
                        f"{key}: expected {expected_value}, got {invariants[key]}"
                    )
            if actual_rows != expected_rows:
                raise AssertionError(
                    "persisted ranking differs from sequential reference"
                )
            return {
                "token": token,
                "users": users,
                "ratings": ratings,
                "invariants": invariants,
                "ranking_items": len(actual_rows),
            }
        finally:
            await cleanup(user_ids, restaurant_ids)


async def run() -> dict[str, object]:
    users = int(os.environ.get("CONSISTENCY_USERS", "8"))
    repetitions = int(os.environ.get("CONSISTENCY_REPETITIONS", "1"))
    timeout = int(os.environ.get("CONSISTENCY_TIMEOUT", "180"))
    if users < 2 or repetitions < 1 or timeout < 1:
        raise ValueError("users >= 2, repetitions >= 1 and timeout >= 1 are required")
    results = [await run_once(users, timeout) for _ in range(repetitions)]
    return {
        "users": users,
        "repetitions": repetitions,
        "results": results,
        "verdict": "approved",
    }


def main() -> None:
    print(json.dumps(asyncio.run(run()), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
