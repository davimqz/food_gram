"""Run and verify the Entrega 1 Locust profiles without keeping test data."""

import asyncio
import csv
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import asyncpg
import httpx
from redis.asyncio import Redis
from redis.exceptions import RedisError

ROOT = Path(__file__).resolve().parents[1]
PROFILES = {
    "smoke": (5, "10s"),
    "10": (10, "30s"),
    "50": (50, "3m"),
    "100": (100, "5m"),
}
PROFILE = os.environ.get("LOADTEST_PROFILE", "10")
BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000")
RUN_TOKEN = str(int(time.time() * 1000))[-9:]


def request_json(url: str, method: str, payload: dict | None = None) -> dict:
    try:
        response = httpx.request(method, url, json=payload, timeout=15)
        response.raise_for_status()
        return response.json() if response.content else {}
    except httpx.HTTPError as error:
        raise RuntimeError(f"{method} {url} falhou: {error}") from error


def setup(users: int, state_path: Path) -> tuple[list[int], list[int]]:
    restaurant_ids: list[int] = []
    user_ids: list[int] = []
    try:
        for index in range(30):
            restaurant = request_json(
                f"{BACKEND_URL}/restaurants",
                "POST",
                {
                    "name": f"MVP Load {RUN_TOKEN} {index}",
                    "cuisine": ["brasileira", "italiana", "japonesa"][index % 3],
                    "price_range": index % 4 + 1,
                    "address": "Rua de carga",
                    "neighborhood": ["Centro", "Norte", "Sul"][index % 3],
                },
            )
            restaurant_ids.append(restaurant["id"])
        profiles: list[dict[str, int | str]] = []
        for index in range(users):
            username = f"seed_{RUN_TOKEN}_{index}"
            user = request_json(
                f"{BACKEND_URL}/users",
                "POST",
                {
                    "username": username,
                    "email": f"{username}@test.com",
                    "display_name": f"Seed {index}",
                    "home_neighborhood": ["Centro", "Norte", "Sul"][index % 3],
                },
            )
            user_ids.append(user["id"])
            profiles.append({"id": user["id"], "username": username})
        state_path.write_text(
            json.dumps(
                {
                    "run_token": RUN_TOKEN,
                    "profiles": profiles,
                    "restaurants": [
                        {"id": restaurant_id} for restaurant_id in restaurant_ids
                    ],
                }
            )
        )
        return restaurant_ids, user_ids
    except Exception:
        asyncio.run(cleanup(restaurant_ids, RUN_TOKEN))
        raise


async def connection() -> asyncpg.Connection:
    return await asyncpg.connect(
        user=os.environ.get("POSTGRES_USER", "foodgram"),
        password=os.environ.get("POSTGRES_PASSWORD", "foodgram"),
        database=os.environ.get("POSTGRES_DB", "foodgram"),
        host=os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
    )


async def database_snapshot(restaurant_ids: list[int]) -> dict[str, int]:
    db = await connection()
    try:
        likes_mismatch = await db.fetchval(
            """
            SELECT count(*) FROM (
                SELECT restaurant.id
                FROM restaurants restaurant
                LEFT JOIN likes liked ON liked.restaurant_id = restaurant.id
                WHERE restaurant.id = ANY($1::int[])
                GROUP BY restaurant.id, restaurant.like_count
                HAVING restaurant.like_count <> count(liked.id)
            ) mismatched
            """,
            restaurant_ids,
        )
        rating_mismatch = await db.fetchval(
            """
            SELECT count(*) FROM (
                SELECT restaurant.id
                FROM restaurants restaurant
                LEFT JOIN reviews review ON review.restaurant_id = restaurant.id
                WHERE restaurant.id = ANY($1::int[])
                GROUP BY restaurant.id, restaurant.rating_count, restaurant.rating_avg
                HAVING restaurant.rating_count <> count(review.id)
                   OR abs(restaurant.rating_avg - COALESCE(avg(review.rating), 0)) > 0.01
            ) mismatched
            """,
            restaurant_ids,
        )
        duplicate_likes = await db.fetchval(
            """
            SELECT count(*) FROM (
                SELECT user_id, restaurant_id
                FROM likes
                WHERE restaurant_id = ANY($1::int[])
                GROUP BY user_id, restaurant_id
                HAVING count(*) > 1
            ) duplicated
            """,
            restaurant_ids,
        )
        deadlocks = await db.fetchval(
            "SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()"
        )
        pending_outbox = await db.fetchval(
            "SELECT count(*) FROM outbox_events WHERE published_at IS NULL"
        )
        return {
            "like_counter_mismatches": int(likes_mismatch or 0),
            "rating_aggregate_mismatches": int(rating_mismatch or 0),
            "duplicate_likes": int(duplicate_likes or 0),
            "deadlocks": int(deadlocks or 0),
            "pending_outbox": int(pending_outbox or 0),
        }
    finally:
        await db.close()


async def wait_for_worker(timeout_seconds: int = 120) -> tuple[int, int]:
    redis = Redis.from_url(
        os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0"), decode_responses=True
    )
    try:
        for _ in range(timeout_seconds * 2):
            db = await connection()
            try:
                pending_outbox = await db.fetchval(
                    "SELECT count(*) FROM outbox_events WHERE published_at IS NULL"
                )
            finally:
                await db.close()
            try:
                pending_stream = (
                    await redis.xpending(
                        "foodgram:recommendations", "recommendation-workers"
                    )
                )["pending"]
            except RedisError:
                pending_stream = 0
            if pending_outbox == 0 and pending_stream == 0:
                return 0, int(await redis.xlen("foodgram:recommendations:dead"))
            await asyncio.sleep(0.5)
        return int(pending_outbox), int(
            await redis.xlen("foodgram:recommendations:dead")
        )
    finally:
        await redis.aclose()


def parse_metrics(csv_prefix: Path) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    with csv_prefix.with_name(f"{csv_prefix.name}_stats.csv").open() as handle:
        for row in csv.DictReader(handle):
            if row.get("Type"):
                result[row["Name"]] = {
                    "requests": row.get("Request Count", ""),
                    "failures": row.get("Failure Count", ""),
                    "rps": row.get("Requests/s", ""),
                    "p50_ms": row.get("50%", ""),
                    "p95_ms": row.get("95%", ""),
                    "p99_ms": row.get("99%", ""),
                }
    return result


async def cleanup(restaurant_ids: list[int], token: str) -> None:
    db = await connection()
    try:
        user_ids = await db.fetch(
            "SELECT id FROM users WHERE username LIKE $1", f"%{token}%"
        )
        ids = [row["id"] for row in user_ids]
        event_ids = await db.fetch(
            """
            SELECT id FROM outbox_events
            WHERE payload ->> 'user_id' = ANY($1::text[])
            """,
            [str(user_id) for user_id in ids],
        )
        job_ids = [f"review.created:{row['id']}" for row in event_ids]
        if job_ids:
            await db.execute(
                "DELETE FROM processed_jobs WHERE job_id = ANY($1::text[])", job_ids
            )
        if event_ids:
            await db.execute(
                "DELETE FROM outbox_events WHERE id = ANY($1::int[])",
                [row["id"] for row in event_ids],
            )
        if restaurant_ids:
            await db.execute(
                "DELETE FROM restaurants WHERE id = ANY($1::int[])", restaurant_ids
            )
        if ids:
            await db.execute("DELETE FROM users WHERE id = ANY($1::int[])", ids)
    finally:
        await db.close()


def main() -> None:
    if PROFILE not in PROFILES:
        raise ValueError(f"LOADTEST_PROFILE deve ser um de {', '.join(PROFILES)}")
    users, duration = PROFILES[PROFILE]
    with tempfile.TemporaryDirectory(prefix="foodgram-mvp-") as directory:
        state_path = Path(directory) / "state.json"
        csv_prefix = Path(directory) / "locust"
        restaurant_ids, _ = setup(users, state_path)
        before = asyncio.run(database_snapshot(restaurant_ids))["deadlocks"]
        try:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "locust",
                    "-f",
                    str(ROOT / "loadtest" / "locustfile_mvp.py"),
                    "--headless",
                    "--users",
                    str(users),
                    "--spawn-rate",
                    str(users),
                    "--run-time",
                    duration,
                    "--host",
                    BACKEND_URL,
                    "--csv",
                    str(csv_prefix),
                    "--only-summary",
                ],
                check=True,
                env={**os.environ, "LOADTEST_STATE": str(state_path)},
            )
            pending_stream, dead_letter = asyncio.run(wait_for_worker())
            snapshot = asyncio.run(database_snapshot(restaurant_ids))
            metrics = parse_metrics(csv_prefix)
            result: dict[str, object] = {
                "profile": PROFILE,
                "users": users,
                "duration": duration,
                "metrics": metrics,
                "invariants": {
                    **snapshot,
                    "deadlocks_during_run": snapshot["deadlocks"] - before,
                    "pending_stream": pending_stream,
                    "dead_letter": dead_letter,
                },
            }
            failures = sum(int(item["failures"] or 0) for item in metrics.values())
            recommendation_p95 = float(metrics["read recommendations"]["p95_ms"] or 0)
            api_p95 = max(float(item["p95_ms"] or 0) for item in metrics.values())
            invalid = {
                key: value
                for key, value in result["invariants"].items()
                if key
                in {
                    "like_counter_mismatches",
                    "rating_aggregate_mismatches",
                    "duplicate_likes",
                    "deadlocks_during_run",
                    "pending_outbox",
                    "pending_stream",
                    "dead_letter",
                }
                and value != 0
            }
            if failures or invalid:
                raise RuntimeError(f"carga com falhas: {json.dumps(result)}")
            if PROFILE == "100" and (api_p95 >= 1000 or recommendation_p95 >= 500):
                raise RuntimeError(
                    f"meta de latência não atingida: {json.dumps(result)}"
                )
            print(json.dumps(result, ensure_ascii=False))
        finally:
            asyncio.run(cleanup(restaurant_ids, RUN_TOKEN))


if __name__ == "__main__":
    main()
