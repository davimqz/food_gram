"""Reproducible RabbitMQ/Locust benchmark for the distributed stack."""

import asyncio
import csv
import json
import math
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import asyncpg
import httpx

ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = ROOT / "infra" / "docker-compose.yml"
PROFILE = os.environ.get("DISTRIBUTED_BENCHMARK_PROFILE", "smoke")
OUTPUT = Path(
    os.environ.get(
        "DISTRIBUTED_BENCHMARK_OUTPUT",
        str(Path(tempfile.gettempdir()) / "foodgram-distributed-benchmark"),
    )
).resolve()
BASE_PROJECT = os.environ.get("DISTRIBUTED_BENCHMARK_PROJECT", "foodgram-benchmark")
BACKEND_PORT = int(os.environ.get("BENCHMARK_BACKEND_PORT", "19000"))
POSTGRES_PORT = int(os.environ.get("BENCHMARK_POSTGRES_PORT", "56432"))
RABBIT_PORT = int(os.environ.get("BENCHMARK_RABBIT_PORT", "57672"))
RABBIT_MANAGEMENT_PORT = int(
    os.environ.get("BENCHMARK_RABBIT_MANAGEMENT_PORT", "16672")
)
DATABASE_NAME = "foodgram_benchmark"
TIMEOUT = int(os.environ.get("DISTRIBUTED_BENCHMARK_TIMEOUT", "300"))
JOB_PATTERN = re.compile(
    r"event=job_acked job_id=(?P<job>\S+).*processed=(?P<processed>True|False)"
    r".*duration_ms=(?P<duration>[0-9.]+)"
)


@dataclass(frozen=True)
class Scenario:
    name: str
    group: str
    users: int
    duration_seconds: int
    workers: int
    processes: int
    repetitions: int


FULL_SCENARIOS = [
    Scenario("growth-u10", "growth", 10, 30, 2, 2, 5),
    Scenario("growth-u50", "growth", 50, 60, 2, 2, 5),
    Scenario("growth-u100", "growth", 100, 90, 2, 2, 5),
    Scenario("topology-w1-p1", "topology", 50, 60, 1, 1, 5),
    Scenario("topology-w1-p2", "topology", 50, 60, 1, 2, 5),
    Scenario("topology-w1-p4", "topology", 50, 60, 1, 4, 5),
    Scenario("topology-w2-p1", "topology", 50, 60, 2, 1, 5),
    Scenario("topology-w2-p2", "topology", 50, 60, 2, 2, 5),
]
SMOKE_SCENARIOS = [
    Scenario("smoke", "smoke", 5, 10, 2, 2, 1),
]


def compose_command(project: str) -> list[str]:
    plugin = subprocess.run(
        ["docker", "compose", "version"],
        check=False,
        capture_output=True,
        text=True,
    )
    if plugin.returncode == 0:
        return ["docker", "compose", "-p", project, "-f", str(COMPOSE_FILE)]
    if shutil.which("docker-compose"):
        return ["docker-compose", "-p", project, "-f", str(COMPOSE_FILE)]
    raise RuntimeError("Docker Compose is required")


def run(
    command: list[str],
    *,
    environment: dict[str, str] | None = None,
    capture: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        check=False,
        text=True,
        capture_output=capture,
    )
    if check and completed.returncode:
        detail = completed.stderr or completed.stdout
        raise RuntimeError(f"command failed ({completed.returncode}): {detail}")
    return completed


def compose(
    prefix: list[str],
    arguments: list[str],
    environment: dict[str, str],
    *,
    capture: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return run(
        [*prefix, *arguments],
        environment=environment,
        capture=capture,
        check=check,
    )


def environment(processes: int) -> dict[str, str]:
    return {
        **os.environ,
        "FOODGRAM_APP_DB": DATABASE_NAME,
        "FOODGRAM_POSTGRES_HOST_PORT": str(POSTGRES_PORT),
        "FOODGRAM_RABBITMQ_HOST_PORT": str(RABBIT_PORT),
        "FOODGRAM_RABBITMQ_MANAGEMENT_HOST_PORT": str(RABBIT_MANAGEMENT_PORT),
        "FOODGRAM_BACKEND_HOST_PORT": str(BACKEND_PORT),
        "FOODGRAM_FRONTEND_HOST_PORT": "13999",
        "FOODGRAM_UNSAFE_DEMO_HOST_PORT": "18999",
        "RECOMMENDATION_PROCESS_COUNT": str(processes),
    }


async def database() -> asyncpg.Connection:
    if DATABASE_NAME != "foodgram_benchmark":
        raise RuntimeError("refusing to access a non-benchmark database")
    return await asyncpg.connect(
        user="foodgram",
        password="foodgram",
        database=DATABASE_NAME,
        host="127.0.0.1",
        port=POSTGRES_PORT,
    )


async def queue_state(
    client: httpx.AsyncClient, name: str = "foodgram.recommendations"
) -> dict[str, int]:
    encoded = name.replace("/", "%2F")
    response = await client.get(
        f"http://127.0.0.1:{RABBIT_MANAGEMENT_PORT}/api/queues/%2F/{encoded}",
        auth=("foodgram", "foodgram"),
    )
    if response.status_code == 404:
        return {"ready": 0, "unacknowledged": 0, "consumers": 0}
    response.raise_for_status()
    body = response.json()
    return {
        "ready": int(body.get("messages_ready", 0)),
        "unacknowledged": int(body.get("messages_unacknowledged", 0)),
        "consumers": int(body.get("consumers", 0)),
    }


async def wait_stack(client: httpx.AsyncClient, workers: int) -> None:
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        try:
            health = await client.get(f"http://127.0.0.1:{BACKEND_PORT}/health")
            queue = await queue_state(client)
            if health.status_code == 200 and queue["consumers"] == workers:
                return
        except httpx.HTTPError:
            pass
        await asyncio.sleep(0.5)
    raise TimeoutError(f"benchmark stack did not reach {workers} consumers")


async def reset_and_seed(
    token: str, users: int, restaurants: int, ratings_per_user: int
) -> dict[str, Any]:
    db = await database()
    try:
        await db.execute(
            "TRUNCATE recommendations, recommendation_runs, processed_jobs, "
            "outbox_events, list_items, lists, follows, likes, reviews, "
            "restaurants, users CASCADE"
        )
        user_rows = await db.fetch(
            "INSERT INTO users (username, email, display_name, home_neighborhood) "
            "SELECT 'bench_' || $1 || '_' || value, "
            "'bench_' || $1 || '_' || value || '@test.com', "
            "'Benchmark ' || value, "
            "(ARRAY['Centro', 'Norte', 'Sul', 'Leste'])[(value % 4) + 1] "
            "FROM generate_series(0, $2::int - 1) AS value "
            "RETURNING id, username",
            token,
            users,
        )
        restaurant_rows = await db.fetch(
            "INSERT INTO restaurants "
            "(name, cuisine, price_range, address, neighborhood, "
            "rating_avg, rating_count, rating_sum, like_count) "
            "SELECT 'Benchmark ' || $1 || ' ' || value, "
            "(ARRAY['regional', 'italiana', 'japonesa', 'vegetariana', 'mexicana'])"
            "[(value % 5) + 1], "
            "(value % 4) + 1, 'Rua Benchmark', "
            "(ARRAY['Centro', 'Norte', 'Sul', 'Leste'])[((value * 3) % 4) + 1], "
            "0, 0, 0, 0 "
            "FROM generate_series(0, $2::int - 1) AS value "
            "RETURNING id",
            token,
            restaurants,
        )
        user_rows = sorted(user_rows, key=lambda row: int(row["id"]))
        restaurant_rows = sorted(restaurant_rows, key=lambda row: int(row["id"]))
        user_ids = [int(row["id"]) for row in user_rows]
        restaurant_ids = [int(row["id"]) for row in restaurant_rows]
        records = [
            (
                user_id,
                restaurant_ids[
                    (user_index * 7 + rating_index * 13) % len(restaurant_ids)
                ],
                1 + ((user_index * 11 + rating_index * 3) % 5),
                "Historical benchmark rating",
            )
            for user_index, user_id in enumerate(user_ids)
            for rating_index in range(ratings_per_user)
        ]
        await db.copy_records_to_table(
            "reviews",
            records=records,
            columns=("user_id", "restaurant_id", "rating", "text"),
        )
        await db.execute(
            "UPDATE restaurants restaurant SET "
            "rating_sum = aggregate.rating_sum, "
            "rating_count = aggregate.rating_count, "
            "rating_avg = aggregate.rating_avg "
            "FROM ("
            "SELECT restaurant_id, SUM(rating)::int AS rating_sum, "
            "COUNT(*)::int AS rating_count, ROUND(AVG(rating)::numeric, 2) AS rating_avg "
            "FROM reviews GROUP BY restaurant_id"
            ") aggregate WHERE aggregate.restaurant_id = restaurant.id"
        )
        return {
            "run_token": token,
            "profiles": [
                {"id": int(row["id"]), "username": row["username"]} for row in user_rows
            ],
            "restaurants": [{"id": item} for item in restaurant_ids],
        }
    finally:
        await db.close()


async def deadlocks() -> int:
    db = await database()
    try:
        value = await db.fetchval(
            "SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()"
        )
        return int(value or 0)
    finally:
        await db.close()


async def event_ids_for_profiles(profile_ids: list[int]) -> list[int]:
    db = await database()
    try:
        rows = await db.fetch(
            "SELECT id FROM outbox_events "
            "WHERE payload ->> 'user_id' = ANY($1::text[]) ORDER BY id",
            [str(value) for value in profile_ids],
        )
        return [int(row["id"]) for row in rows]
    finally:
        await db.close()


async def wait_drain(
    client: httpx.AsyncClient, profile_ids: list[int]
) -> tuple[list[int], float]:
    started = time.monotonic()
    deadline = started + TIMEOUT
    while time.monotonic() < deadline:
        event_ids = await event_ids_for_profiles(profile_ids)
        db = await database()
        try:
            pending = (
                int(
                    await db.fetchval(
                        "SELECT count(*) FROM outbox_events "
                        "WHERE id = ANY($1::int[]) AND published_at IS NULL",
                        event_ids,
                    )
                    or 0
                )
                if event_ids
                else 0
            )
            processed = (
                int(
                    await db.fetchval(
                        "SELECT count(*) FROM processed_jobs "
                        "WHERE job_id = ANY($1::text[])",
                        [f"review.created:{value}" for value in event_ids],
                    )
                    or 0
                )
                if event_ids
                else 0
            )
        finally:
            await db.close()
        queue = await queue_state(client)
        if (
            event_ids
            and pending == 0
            and processed == len(event_ids)
            and queue["ready"] == 0
            and queue["unacknowledged"] == 0
        ):
            return event_ids, time.monotonic() - started
        await asyncio.sleep(0.25)
    raise TimeoutError("outbox and RabbitMQ did not drain")


def parse_percent(value: str) -> float:
    return float(value.strip().removesuffix("%") or 0)


def parse_bytes(value: str) -> float:
    match = re.fullmatch(r"([0-9.]+)\s*([A-Za-z]+)", value.strip())
    if match is None:
        return 0.0
    number, unit = match.groups()
    powers = {
        "B": 1,
        "kB": 1000,
        "KB": 1000,
        "KiB": 1024,
        "MB": 1000**2,
        "MiB": 1024**2,
        "GB": 1000**3,
        "GiB": 1024**3,
    }
    return float(number) * powers.get(unit, 1)


def resource_snapshot(container_ids: list[str]) -> list[dict[str, Any]]:
    if not container_ids:
        return []
    completed = run(
        [
            "docker",
            "stats",
            "--no-stream",
            "--format",
            "{{json .}}",
            *container_ids,
        ],
        capture=True,
    )
    result = []
    for line in completed.stdout.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        used_memory = row.get("MemUsage", "0 B / 0 B").split("/", 1)[0].strip()
        result.append(
            {
                "container": row.get("Name") or row.get("ID"),
                "cpu_percent": parse_percent(row.get("CPUPerc", "0%")),
                "memory_bytes": parse_bytes(used_memory),
                "recorded_at": time.time(),
            }
        )
    return result


async def sampler(
    stop: asyncio.Event,
    client: httpx.AsyncClient,
    container_ids: list[str],
    queue_samples: list[dict[str, Any]],
    resource_samples: list[dict[str, Any]],
) -> None:
    next_resource = 0.0
    while not stop.is_set():
        now = time.monotonic()
        try:
            queue_samples.append(
                {"recorded_at": time.time(), **await queue_state(client)}
            )
        except httpx.HTTPError:
            pass
        if now >= next_resource:
            resource_samples.extend(
                await asyncio.to_thread(resource_snapshot, container_ids)
            )
            next_resource = now + 2
        try:
            await asyncio.wait_for(stop.wait(), timeout=0.25)
        except TimeoutError:
            pass


def parse_locust(csv_prefix: Path) -> dict[str, dict[str, float | int]]:
    result: dict[str, dict[str, float | int]] = {}
    with csv_prefix.with_name(f"{csv_prefix.name}_stats.csv").open() as handle:
        for row in csv.DictReader(handle):
            name = row.get("Name", "")
            if not name:
                continue
            result[name] = {
                "requests": int(row.get("Request Count") or 0),
                "failures": int(row.get("Failure Count") or 0),
                "p50_ms": float(row.get("50%") or 0),
                "p95_ms": float(row.get("95%") or 0),
                "average_ms": float(row.get("Average Response Time") or 0),
                "requests_per_second": float(row.get("Requests/s") or 0),
            }
    aggregate = result.get("Aggregated")
    if aggregate is None:
        raise RuntimeError("Locust aggregate metrics are missing")
    return result


def percentile(values: list[float], proportion: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = max(0, math.ceil(len(ordered) * proportion) - 1)
    return ordered[index]


def service_logs(
    prefix: list[str], environment_values: dict[str, str], service: str
) -> str:
    return compose(
        prefix,
        ["logs", "--no-color", service],
        environment_values,
        capture=True,
    ).stdout


def job_durations(
    prefix: list[str],
    environment_values: dict[str, str],
    event_ids: list[int],
    workers: int,
) -> list[float]:
    expected = {f"review.created:{value}" for value in event_ids}
    found: dict[str, float] = {}
    services = ["worker"] + (["worker-2"] if workers == 2 else [])
    for service in services:
        for match in JOB_PATTERN.finditer(
            service_logs(prefix, environment_values, service)
        ):
            if match["job"] in expected and match["processed"] == "True":
                found[match["job"]] = float(match["duration"])
    if set(found) != expected:
        missing = sorted(expected - set(found))
        raise RuntimeError(f"job duration logs missing for: {missing[:5]}")
    return list(found.values())


async def invariants(
    client: httpx.AsyncClient,
    event_ids: list[int],
    baseline_deadlocks: int,
) -> dict[str, int | float]:
    db = await database()
    try:
        like_mismatches = int(
            await db.fetchval(
                "SELECT count(*) FROM ("
                "SELECT restaurant.id FROM restaurants restaurant "
                "LEFT JOIN likes liked ON liked.restaurant_id = restaurant.id "
                "GROUP BY restaurant.id, restaurant.like_count "
                "HAVING restaurant.like_count <> count(liked.id)"
                ") mismatched"
            )
            or 0
        )
        rating_mismatches = int(
            await db.fetchval(
                "SELECT count(*) FROM ("
                "SELECT restaurant.id FROM restaurants restaurant "
                "LEFT JOIN reviews review ON review.restaurant_id = restaurant.id "
                "GROUP BY restaurant.id, restaurant.rating_sum, "
                "restaurant.rating_count, restaurant.rating_avg "
                "HAVING restaurant.rating_sum <> COALESCE(sum(review.rating), 0) "
                "OR restaurant.rating_count <> count(review.id) "
                "OR restaurant.rating_avg <> "
                "COALESCE(round(avg(review.rating)::numeric, 2), 0)"
                ") mismatched"
            )
            or 0
        )
        duplicate_likes = int(
            await db.fetchval(
                "SELECT count(*) FROM ("
                "SELECT user_id, restaurant_id FROM likes "
                "GROUP BY user_id, restaurant_id HAVING count(*) > 1"
                ") duplicated"
            )
            or 0
        )
        current_deadlocks = int(
            await db.fetchval(
                "SELECT deadlocks FROM pg_stat_database "
                "WHERE datname = current_database()"
            )
            or 0
        )
        processed = int(
            await db.fetchval(
                "SELECT count(*) FROM processed_jobs WHERE job_id = ANY($1::text[])",
                [f"review.created:{value}" for value in event_ids],
            )
            or 0
        )
        pipeline_seconds = float(
            await db.fetchval(
                "SELECT COALESCE(EXTRACT(EPOCH FROM "
                "(MAX(processed.processed_at) - MIN(event.created_at))), 0) "
                "FROM outbox_events event JOIN processed_jobs processed "
                "ON processed.job_id = 'review.created:' || event.id::text "
                "WHERE event.id = ANY($1::int[])",
                event_ids,
            )
            or 0
        )
    finally:
        await db.close()
    main = await queue_state(client)
    dead = await queue_state(client, "foodgram.recommendations.dead")
    return {
        "like_counter_mismatches": like_mismatches,
        "rating_aggregate_mismatches": rating_mismatches,
        "duplicate_likes": duplicate_likes,
        "deadlocks_during_run": current_deadlocks - baseline_deadlocks,
        "processed_jobs": processed,
        "event_count": len(event_ids),
        "queue_ready": main["ready"],
        "queue_unacknowledged": main["unacknowledged"],
        "dead_letter": dead["ready"] + dead["unacknowledged"],
        "pipeline_seconds": pipeline_seconds,
        "pipeline_events_per_second": (
            len(event_ids) / pipeline_seconds if pipeline_seconds > 0 else 0
        ),
    }


def container_ids(
    prefix: list[str], environment_values: dict[str, str], workers: int
) -> list[str]:
    services = ["backend", "publisher", "postgres", "rabbitmq", "worker"]
    if workers == 2:
        services.append("worker-2")
    return [
        value
        for service in services
        if (
            value := compose(
                prefix,
                ["ps", "-q", service],
                environment_values,
                capture=True,
            ).stdout.strip()
        )
    ]


async def execute_run(
    scenario: Scenario,
    repetition: int,
    prefix: list[str],
    environment_values: dict[str, str],
    run_output: Path,
    dataset: tuple[int, int, int],
) -> dict[str, Any]:
    token = f"{scenario.name.replace('-', '_')}_{repetition}"
    state = await reset_and_seed(token, *dataset)
    state_path = run_output / "state.json"
    state_path.write_text(json.dumps(state))
    baseline_deadlocks = await deadlocks()
    csv_prefix = run_output / "locust"
    queue_samples: list[dict[str, Any]] = []
    resource_samples: list[dict[str, Any]] = []
    stop = asyncio.Event()
    async with httpx.AsyncClient(timeout=15) as client:
        sample_task = asyncio.create_task(
            sampler(
                stop,
                client,
                container_ids(prefix, environment_values, scenario.workers),
                queue_samples,
                resource_samples,
            )
        )
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "locust",
            "-f",
            str(ROOT / "loadtest" / "locustfile_mvp.py"),
            "--headless",
            "--users",
            str(scenario.users),
            "--spawn-rate",
            str(scenario.users),
            "--run-time",
            f"{scenario.duration_seconds}s",
            "--host",
            f"http://127.0.0.1:{BACKEND_PORT}",
            "--csv",
            str(csv_prefix),
            "--only-summary",
            env={
                **os.environ,
                "LOADTEST_STATE": str(state_path),
                "LOCUST_RANDOM_SEED": str(20261123 + repetition),
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode:
            stop.set()
            await sample_task
            raise RuntimeError(f"Locust failed: {stdout.decode()}\n{stderr.decode()}")
        profile_ids = [int(item["id"]) for item in state["profiles"][: scenario.users]]
        event_ids, drain_seconds = await wait_drain(client, profile_ids)
        stop.set()
        await sample_task
        metrics = parse_locust(csv_prefix)
        durations = job_durations(
            prefix, environment_values, event_ids, scenario.workers
        )
        checks = await invariants(client, event_ids, baseline_deadlocks)

    failures = sum(
        int(item["failures"]) for name, item in metrics.items() if name != "Aggregated"
    )
    invalid = {
        key: value
        for key, value in checks.items()
        if key
        in {
            "like_counter_mismatches",
            "rating_aggregate_mismatches",
            "duplicate_likes",
            "deadlocks_during_run",
            "queue_ready",
            "queue_unacknowledged",
            "dead_letter",
        }
        and value != 0
    }
    if failures or invalid or checks["processed_jobs"] != checks["event_count"]:
        raise RuntimeError(
            f"benchmark invariants failed: failures={failures}, "
            f"invalid={invalid}, checks={checks}"
        )
    result = {
        "scenario": asdict(scenario),
        "repetition": repetition,
        "http": metrics,
        "jobs": {
            "count": len(durations),
            "median_ms": statistics.median(durations),
            "p95_ms": percentile(durations, 0.95),
            "minimum_ms": min(durations),
            "maximum_ms": max(durations),
        },
        "queue": {
            "peak_ready": max(
                (int(item["ready"]) for item in queue_samples), default=0
            ),
            "peak_unacknowledged": max(
                (int(item["unacknowledged"]) for item in queue_samples), default=0
            ),
            "drain_seconds_after_locust": drain_seconds,
        },
        "resources": {
            "peak_cpu_percent": max(
                (float(item["cpu_percent"]) for item in resource_samples), default=0
            ),
            "peak_memory_bytes": max(
                (float(item["memory_bytes"]) for item in resource_samples), default=0
            ),
        },
        "invariants": checks,
        "verdict": "approved",
    }
    (run_output / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    write_csv(run_output / "queue_samples.csv", queue_samples)
    write_csv(run_output / "resource_samples.csv", resource_samples)
    return result


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        path.write_text("")
        return
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def aggregate(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    aggregated = []
    for scenario in sorted({item["scenario"]["name"] for item in results}):
        rows = [item for item in results if item["scenario"]["name"] == scenario]
        definition = rows[0]["scenario"]
        aggregated.append(
            {
                **definition,
                "valid_repetitions": len(rows),
                "http_rps_median": statistics.median(
                    row["http"]["Aggregated"]["requests_per_second"] for row in rows
                ),
                "http_p50_ms_median": statistics.median(
                    row["http"]["Aggregated"]["p50_ms"] for row in rows
                ),
                "http_p95_ms_median": statistics.median(
                    row["http"]["Aggregated"]["p95_ms"] for row in rows
                ),
                "job_median_ms": statistics.median(
                    row["jobs"]["median_ms"] for row in rows
                ),
                "job_p95_ms": statistics.median(row["jobs"]["p95_ms"] for row in rows),
                "pipeline_eps_median": statistics.median(
                    row["invariants"]["pipeline_events_per_second"] for row in rows
                ),
                "peak_queue_ready_max": max(row["queue"]["peak_ready"] for row in rows),
                "peak_cpu_percent_max": max(
                    row["resources"]["peak_cpu_percent"] for row in rows
                ),
                "peak_memory_bytes_max": max(
                    row["resources"]["peak_memory_bytes"] for row in rows
                ),
                "http_p95_ms_min": min(
                    row["http"]["Aggregated"]["p95_ms"] for row in rows
                ),
                "http_p95_ms_max": max(
                    row["http"]["Aggregated"]["p95_ms"] for row in rows
                ),
            }
        )
    return aggregated


def svg_chart(
    path: Path,
    rows: list[dict[str, Any]],
    key: str,
    title: str,
    suffix: str,
) -> None:
    width, height = 1000, 440
    left, top, bottom = 70, 50, 110
    usable_height = height - top - bottom
    maximum = max((float(row[key]) for row in rows), default=1) or 1
    bar_width = max(20, (width - left - 30) / max(len(rows), 1) - 16)
    items = [
        (
            row["name"],
            float(row[key]),
            left + index * ((width - left - 30) / max(len(rows), 1)) + 8,
        )
        for index, row in enumerate(rows)
    ]
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        (
            f'<text x="{width / 2}" y="28" text-anchor="middle" '
            f'font-family="sans-serif" font-size="18">{title}</text>'
        ),
        (
            f'<line x1="{left}" y1="{top}" x2="{left}" y2="{height - bottom}" '
            'stroke="#333"/>'
        ),
        (
            f'<line x1="{left}" y1="{height - bottom}" x2="{width - 20}" '
            f'y2="{height - bottom}" stroke="#333"/>'
        ),
    ]
    for label, value, x in items:
        bar_height = usable_height * value / maximum
        y = height - bottom - bar_height
        elements.extend(
            [
                (
                    f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_width:.1f}" '
                    f'height="{bar_height:.1f}" fill="#2563eb"/>'
                ),
                (
                    f'<text x="{x + bar_width / 2:.1f}" y="{y - 6:.1f}" '
                    f'text-anchor="middle" font-family="sans-serif" font-size="11">'
                    f"{value:.2f}{suffix}</text>"
                ),
                (
                    f'<text x="{x + bar_width / 2:.1f}" y="{height - bottom + 18}" '
                    'text-anchor="end" transform="rotate(-35 '
                    f'{x + bar_width / 2:.1f} {height - bottom + 18})" '
                    f'font-family="sans-serif" font-size="10">{label}</text>'
                ),
            ]
        )
    elements.append("</svg>")
    path.write_text("\n".join(elements) + "\n")


def environment_report(prefix: list[str]) -> dict[str, Any]:
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "docker": run(["docker", "--version"], capture=True).stdout.strip(),
        "compose": run([*prefix, "version"], capture=True).stdout.strip(),
        "dataset": {
            "users": 100 if PROFILE == "full" else 12,
            "restaurants": 200 if PROFILE == "full" else 30,
            "ratings_per_user": 15 if PROFILE == "full" else 5,
        },
    }


async def run_scenario(
    scenario: Scenario, results: list[dict[str, Any]], dataset: tuple[int, int, int]
) -> None:
    if not BASE_PROJECT.startswith("foodgram-benchmark"):
        raise RuntimeError(
            "DISTRIBUTED_BENCHMARK_PROJECT must start with foodgram-benchmark"
        )
    project = f"{BASE_PROJECT}-{scenario.name}"
    prefix = compose_command(project)
    environment_values = environment(scenario.processes)
    services = [
        "postgres",
        "rabbitmq",
        "migrate",
        "backend",
        "publisher",
        "worker",
    ]
    if scenario.workers == 2:
        services.append("worker-2")
    print(
        f"[benchmark] scenario={scenario.name} users={scenario.users} "
        f"duration={scenario.duration_seconds}s workers={scenario.workers} "
        f"processes={scenario.processes}",
        flush=True,
    )
    compose(prefix, ["up", "-d", "--build", *services], environment_values)
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            await wait_stack(client, scenario.workers)
        for repetition in range(1, scenario.repetitions + 1):
            print(
                f"[benchmark] scenario={scenario.name} "
                f"repetition={repetition}/{scenario.repetitions} starting",
                flush=True,
            )
            run_output = OUTPUT / scenario.name / f"run-{repetition}"
            run_output.mkdir(parents=True, exist_ok=True)
            result = await execute_run(
                scenario,
                repetition,
                prefix,
                environment_values,
                run_output,
                dataset,
            )
            results.append(result)
            print(
                f"[benchmark] scenario={scenario.name} "
                f"repetition={repetition}/{scenario.repetitions} "
                f"approved rps={result['http']['Aggregated']['requests_per_second']:.2f} "
                f"p95={result['http']['Aggregated']['p95_ms']:.1f}ms",
                flush=True,
            )
    finally:
        compose(
            prefix,
            ["down", "-v", "--remove-orphans"],
            environment_values,
            check=False,
        )


async def main_async() -> dict[str, Any]:
    if PROFILE not in {"smoke", "full"}:
        raise ValueError("DISTRIBUTED_BENCHMARK_PROFILE must be smoke or full")
    scenarios = FULL_SCENARIOS if PROFILE == "full" else SMOKE_SCENARIOS
    dataset = (100, 200, 15) if PROFILE == "full" else (12, 30, 5)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    for scenario in scenarios:
        await run_scenario(scenario, results, dataset)
    print("[benchmark] all scenarios complete; aggregating evidence", flush=True)
    summary_rows = aggregate(results)
    if PROFILE == "full" and any(row["valid_repetitions"] != 5 for row in summary_rows):
        raise RuntimeError("every full benchmark scenario requires five repetitions")
    prefix = compose_command(f"{BASE_PROJECT}-environment")
    summary = {
        "profile": PROFILE,
        "environment": environment_report(prefix),
        "scenarios": [asdict(item) for item in scenarios],
        "aggregate": summary_rows,
        "runs": results,
        "verdict": "approved",
    }
    (OUTPUT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    write_csv(OUTPUT / "aggregate.csv", summary_rows)
    svg_chart(
        OUTPUT / "http-p95.svg",
        summary_rows,
        "http_p95_ms_median",
        "HTTP p95 mediano por cenário",
        " ms",
    )
    svg_chart(
        OUTPUT / "http-throughput.svg",
        summary_rows,
        "http_rps_median",
        "Throughput HTTP mediano por cenário",
        " req/s",
    )
    svg_chart(
        OUTPUT / "job-duration.svg",
        summary_rows,
        "job_median_ms",
        "Duração mediana dos jobs por cenário",
        " ms",
    )
    return summary


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="foodgram-benchmark-"):
        result = asyncio.run(main_async())
    print(
        json.dumps(
            {
                "profile": result["profile"],
                "aggregate": result["aggregate"],
                "verdict": result["verdict"],
                "output": str(OUTPUT),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
