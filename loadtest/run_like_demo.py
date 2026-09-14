"""Run a reproducible Locust comparison of unsafe and production restaurant likes."""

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

ROOT = Path(__file__).resolve().parents[1]
MODE = os.environ.get("LOADTEST_MODE", "safe")
USERS = int(os.environ.get("LOADTEST_USERS", "20"))
RUN_TIME = os.environ.get("LOADTEST_DURATION", "20s")
BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000")
UNSAFE_URL = os.environ.get("UNSAFE_URL", "http://127.0.0.1:8001")
RUN_ID = f"{MODE}-{int(time.time() * 1000)}"
RUN_TOKEN = str(int(time.time() * 1000))[-9:]


def request_json(url: str, method: str, payload: dict | None = None) -> dict:
    try:
        response = httpx.request(method, url, json=payload, timeout=15)
        response.raise_for_status()
        return response.json() if response.content else {}
    except httpx.HTTPError as error:
        raise RuntimeError(f"{method} {url} falhou: {error}") from error


def prepare(state_path: Path) -> tuple[int, list[int]]:
    restaurant = request_json(
        f"{BACKEND_URL}/restaurants",
        "POST",
        {
            "name": f"Locust {RUN_ID}",
            "cuisine": "teste",
            "price_range": 2,
            "address": "Rua de carga",
        },
    )
    user_ids: list[int] = []
    try:
        for index in range(USERS):
            user = request_json(
                f"{BACKEND_URL}/users",
                "POST",
                {
                    "username": f"load_{MODE[0]}_{RUN_TOKEN}_{index}",
                    "email": f"load_{MODE[0]}_{RUN_TOKEN}_{index}@test.com",
                    "display_name": f"Locust {index}",
                },
            )
            user_ids.append(user["id"])
        if MODE == "unsafe":
            request_json(f"{UNSAFE_URL}/restaurants/{restaurant['id']}/reset", "POST")
        state_path.write_text(
            json.dumps({"restaurant_id": restaurant["id"], "user_ids": user_ids})
        )
        return restaurant["id"], user_ids
    except Exception:
        cleanup(restaurant["id"], user_ids)
        raise


async def inspect(restaurant_id: int) -> dict[str, int]:
    connection = await asyncpg.connect(
        user=os.environ.get("POSTGRES_USER", "foodgram"),
        password=os.environ.get("POSTGRES_PASSWORD", "foodgram"),
        database=os.environ.get("POSTGRES_DB", "foodgram"),
        host=os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
    )
    try:
        row = await connection.fetchrow(
            "SELECT like_count FROM restaurants WHERE id = $1", restaurant_id
        )
        likes = await connection.fetchval(
            "SELECT count(*) FROM likes WHERE restaurant_id = $1", restaurant_id
        )
        return {"like_count": int(row["like_count"]), "unique_like_rows": int(likes)}
    finally:
        await connection.close()


def locust_metrics(csv_prefix: Path) -> dict[str, str]:
    with csv_prefix.with_name(f"{csv_prefix.name}_stats.csv").open() as handle:
        for row in csv.DictReader(handle):
            if row.get("Type") == "POST":
                return {
                    "request_count": row.get("Request Count", ""),
                    "failure_count": row.get("Failure Count", ""),
                    "p50_ms": row.get("50%", ""),
                    "p95_ms": row.get("95%", ""),
                    "p99_ms": row.get("99%", ""),
                }
    return {}


def cleanup(restaurant_id: int, user_ids: list[int]) -> None:
    try:
        request_json(f"{BACKEND_URL}/restaurants/{restaurant_id}", "DELETE")
    finally:
        for user_id in user_ids:
            try:
                request_json(f"{BACKEND_URL}/users/{user_id}", "DELETE")
            except RuntimeError:
                pass


def main() -> None:
    if MODE not in {"safe", "unsafe"}:
        raise ValueError("LOADTEST_MODE deve ser safe ou unsafe")
    if USERS < 2:
        raise ValueError("LOADTEST_USERS deve ser ao menos 2")
    with tempfile.TemporaryDirectory(prefix="foodgram-like-") as directory:
        state_path = Path(directory) / "state.json"
        csv_prefix = Path(directory) / "locust"
        restaurant_id, user_ids = prepare(state_path)
        target = BACKEND_URL if MODE == "safe" else UNSAFE_URL
        environment = {
            **os.environ,
            "LOADTEST_MODE": MODE,
            "LOADTEST_STATE": str(state_path),
        }
        try:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "locust",
                    "-f",
                    str(ROOT / "loadtest" / "locustfile_like.py"),
                    "--headless",
                    "--users",
                    str(USERS),
                    "--spawn-rate",
                    str(USERS),
                    "--run-time",
                    RUN_TIME,
                    "--host",
                    target,
                    "--csv",
                    str(csv_prefix),
                    "--only-summary",
                ],
                check=True,
                env=environment,
            )
            observed = asyncio.run(inspect(restaurant_id))
            result: dict[str, object] = {
                "mode": MODE,
                "expected_distinct_likes": USERS,
                **observed,
                "metrics": locust_metrics(csv_prefix),
            }
            if observed["unique_like_rows"] != USERS:
                raise RuntimeError(f"linhas únicas incorretas: {json.dumps(result)}")
            if MODE == "safe" and observed["like_count"] != USERS:
                raise RuntimeError(f"contador seguro incorreto: {json.dumps(result)}")
            if MODE == "unsafe" and observed["like_count"] >= USERS:
                raise RuntimeError(f"lost update não observado: {json.dumps(result)}")
            print(json.dumps(result, ensure_ascii=False))
        finally:
            cleanup(restaurant_id, user_ids)


if __name__ == "__main__":
    main()
