"""Kill a real RabbitMQ consumer and prove redelivery without data loss."""

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import asyncpg
import httpx

ROOT = Path(__file__).resolve().parents[2]
BASE_COMPOSE = ROOT / "infra" / "docker-compose.yml"
FAULT_COMPOSE = ROOT / "infra" / "docker-compose.fault-demo.yml"
PROFILE = os.environ.get("FAULT_DEMO_PROFILE", "smoke")
OUTPUT = Path(
    os.environ.get(
        "FAULT_EVIDENCE_DIR",
        str(Path(tempfile.gettempdir()) / "foodgram-fault-tolerance"),
    )
).resolve()
BASE_PROJECT = os.environ.get("FAULT_DEMO_PROJECT", "foodgram-fault-demo")
BACKEND_PORT = int(os.environ.get("FAULT_BACKEND_PORT", "18000"))
POSTGRES_PORT = int(os.environ.get("FAULT_POSTGRES_PORT", "55432"))
RABBIT_MANAGEMENT_PORT = int(os.environ.get("FAULT_RABBIT_MANAGEMENT_PORT", "15673"))
RABBIT_PORT = int(os.environ.get("FAULT_RABBIT_PORT", "55672"))
TIMEOUT = int(os.environ.get("FAULT_DEMO_TIMEOUT", "120"))


def command_prefix(project: str) -> list[str]:
    plugin = subprocess.run(
        ["docker", "compose", "version"],
        check=False,
        capture_output=True,
        text=True,
    )
    if plugin.returncode == 0:
        return [
            "docker",
            "compose",
            "-p",
            project,
            "-f",
            str(BASE_COMPOSE),
            "-f",
            str(FAULT_COMPOSE),
        ]
    if shutil.which("docker-compose"):
        return [
            "docker-compose",
            "-p",
            project,
            "-f",
            str(BASE_COMPOSE),
            "-f",
            str(FAULT_COMPOSE),
        ]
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


def compose_environment(mode: str) -> dict[str, str]:
    return {
        **os.environ,
        "FOODGRAM_APP_DB": "foodgram_fault_demo",
        "FOODGRAM_POSTGRES_HOST_PORT": str(POSTGRES_PORT),
        "FOODGRAM_RABBITMQ_HOST_PORT": str(RABBIT_PORT),
        "FOODGRAM_RABBITMQ_MANAGEMENT_HOST_PORT": str(RABBIT_MANAGEMENT_PORT),
        "FOODGRAM_BACKEND_HOST_PORT": str(BACKEND_PORT),
        "FOODGRAM_FRONTEND_HOST_PORT": "13000",
        "FOODGRAM_UNSAFE_DEMO_HOST_PORT": "18001",
        "FOODGRAM_FAULT_DEMO_MODE": mode,
        "FOODGRAM_FAULT_DEMO_SECONDS": os.environ.get("FAULT_DEMO_HOLD_SECONDS", "15"),
        "RECOMMENDATION_PROCESS_COUNT": "1",
    }


async def database() -> asyncpg.Connection:
    return await asyncpg.connect(
        user="foodgram",
        password="foodgram",
        database="foodgram_fault_demo",
        host="127.0.0.1",
        port=POSTGRES_PORT,
    )


async def queue_state(client: httpx.AsyncClient) -> dict[str, int]:
    response = await client.get(
        f"http://127.0.0.1:{RABBIT_MANAGEMENT_PORT}"
        "/api/queues/%2F/foodgram.recommendations",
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


async def dead_letter_count(client: httpx.AsyncClient) -> int:
    response = await client.get(
        f"http://127.0.0.1:{RABBIT_MANAGEMENT_PORT}"
        "/api/queues/%2F/foodgram.recommendations.dead",
        auth=("foodgram", "foodgram"),
    )
    if response.status_code == 404:
        return 0
    response.raise_for_status()
    body = response.json()
    return int(body.get("messages_ready", 0)) + int(
        body.get("messages_unacknowledged", 0)
    )


async def wait_stack(client: httpx.AsyncClient) -> None:
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        try:
            health = await client.get(f"http://127.0.0.1:{BACKEND_PORT}/health")
            queue = await queue_state(client)
            if health.status_code == 200 and queue["consumers"] == 2:
                return
        except httpx.HTTPError:
            pass
        await asyncio.sleep(0.5)
    raise TimeoutError("fault-demo stack did not become ready with two consumers")


async def create_fixture(client: httpx.AsyncClient, token: str) -> tuple[int, int]:
    users = []
    for index in range(2):
        response = await client.post(
            f"http://127.0.0.1:{BACKEND_PORT}/users",
            json={
                "username": f"fault_{token}_{index}",
                "email": f"fault_{token}_{index}@test.com",
                "display_name": f"Fault demo {index}",
                "home_neighborhood": "Centro",
            },
        )
        response.raise_for_status()
        users.append(int(response.json()["id"]))
    restaurants = []
    for index in range(2):
        response = await client.post(
            f"http://127.0.0.1:{BACKEND_PORT}/restaurants",
            json={
                "name": f"Fault demo {token} {index}",
                "cuisine": "regional",
                "price_range": 2,
                "address": "Rua Fault Demo",
                "neighborhood": "Centro",
            },
        )
        response.raise_for_status()
        restaurants.append(int(response.json()["id"]))
    response = await client.post(
        f"http://127.0.0.1:{BACKEND_PORT}/reviews",
        json={
            "user_id": users[0],
            "restaurant_id": restaurants[0],
            "rating": 5,
            "text": "Fault tolerance evidence",
        },
    )
    response.raise_for_status()
    return users[0], restaurants[1]


async def find_job_id(user_id: int) -> str:
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        db = await database()
        try:
            event_id = await db.fetchval(
                "SELECT id FROM outbox_events "
                "WHERE payload ->> 'user_id' = $1 ORDER BY id DESC LIMIT 1",
                str(user_id),
            )
        finally:
            await db.close()
        if event_id:
            return f"review.created:{event_id}"
        await asyncio.sleep(0.1)
    raise TimeoutError("outbox event was not created")


def service_logs(prefix: list[str], environment: dict[str, str], service: str) -> str:
    return compose(
        prefix,
        ["logs", "--no-color", service],
        environment,
        capture=True,
    ).stdout


async def wait_fault_holder(
    prefix: list[str],
    environment: dict[str, str],
    job_id: str,
    mode: str,
) -> tuple[str, str]:
    marker = f"event=fault_hold point={mode} job_id={job_id}"
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        for service in ("worker", "worker-2"):
            logs = service_logs(prefix, environment, service)
            if marker in logs:
                return service, logs
        await asyncio.sleep(0.1)
    raise TimeoutError(f"no worker entered {mode} for {job_id}")


async def snapshot(
    client: httpx.AsyncClient,
    job_id: str,
    user_id: int,
    candidate_id: int,
) -> dict[str, Any]:
    db = await database()
    try:
        processed = await db.fetchval(
            "SELECT count(*) FROM processed_jobs WHERE job_id = $1", job_id
        )
        event_id = int(job_id.rsplit(":", 1)[1])
        published = await db.fetchval(
            "SELECT published_at IS NOT NULL FROM outbox_events WHERE id = $1",
            event_id,
        )
        duplicate_recommendations = await db.fetchval(
            "SELECT count(*) FROM ("
            "SELECT user_id, restaurant_id FROM recommendations "
            "GROUP BY user_id, restaurant_id HAVING count(*) > 1"
            ") duplicated"
        )
    finally:
        await db.close()
    ranking = await client.get(
        f"http://127.0.0.1:{BACKEND_PORT}/recommendations",
        params={"user_id": user_id},
    )
    ranking.raise_for_status()
    body = ranking.json()
    return {
        "queue": await queue_state(client),
        "dead_letter": await dead_letter_count(client),
        "processed_jobs": int(processed),
        "outbox_published": bool(published),
        "duplicate_recommendations": int(duplicate_recommendations),
        "ranking_status": body["status"],
        "candidate_present": any(
            item["restaurant"]["id"] == candidate_id for item in body["items"]
        ),
    }


async def wait_recovery(
    client: httpx.AsyncClient,
    prefix: list[str],
    environment: dict[str, str],
    survivor: str,
    job_id: str,
    expected_processed: bool,
    user_id: int,
    candidate_id: int,
) -> tuple[dict[str, Any], str]:
    expected = f"processed={expected_processed} redelivered=True"
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        logs = service_logs(prefix, environment, survivor)
        state = await snapshot(client, job_id, user_id, candidate_id)
        if (
            f"event=job_acked job_id={job_id}" in logs
            and expected in logs
            and state["processed_jobs"] == 1
            and state["queue"]["ready"] == 0
            and state["queue"]["unacknowledged"] == 0
        ):
            return state, logs
        await asyncio.sleep(0.25)
    raise TimeoutError("surviving worker did not finish the redelivered job")


def container_ids(prefix: list[str], environment: dict[str, str]) -> dict[str, str]:
    return {
        service: compose(
            prefix,
            ["ps", "-q", service],
            environment,
            capture=True,
        ).stdout.strip()
        for service in ("worker", "worker-2")
    }


async def run_scenario(mode: str, output: Path) -> dict[str, Any]:
    if not BASE_PROJECT.startswith("foodgram-fault-"):
        raise RuntimeError("FAULT_DEMO_PROJECT must start with foodgram-fault-")
    project = f"{BASE_PROJECT}-{mode.replace('_', '-')}"
    prefix = command_prefix(project)
    environment = compose_environment(mode)
    output.mkdir(parents=True, exist_ok=True)
    compose(
        prefix,
        [
            "up",
            "-d",
            "--build",
            "postgres",
            "rabbitmq",
            "migrate",
            "backend",
            "publisher",
            "worker",
            "worker-2",
        ],
        environment,
    )
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            await wait_stack(client)
            containers = container_ids(prefix, environment)
            if not all(containers.values()):
                raise RuntimeError("both worker container ids are required")
            run(["docker", "update", "--restart=no", *containers.values()])
            token = uuid4().hex[:10]
            user_id, candidate_id = await create_fixture(client, token)
            job_id = await find_job_id(user_id)
            holder, holder_logs = await wait_fault_holder(
                prefix, environment, job_id, mode
            )
            survivor = "worker-2" if holder == "worker" else "worker"
            unack_deadline = time.monotonic() + TIMEOUT
            while True:
                before = await snapshot(client, job_id, user_id, candidate_id)
                if before["queue"]["unacknowledged"] == 1:
                    break
                if time.monotonic() >= unack_deadline:
                    raise AssertionError(
                        f"fault holder must own one unacknowledged message: {before}"
                    )
                await asyncio.sleep(0.1)
            run(["docker", "kill", "--signal=KILL", containers[holder]])
            during = await snapshot(client, job_id, user_id, candidate_id)
            expected_processed = mode == "before_process"
            after, survivor_logs = await wait_recovery(
                client,
                prefix,
                environment,
                survivor,
                job_id,
                expected_processed,
                user_id,
                candidate_id,
            )
            run(
                [
                    "docker",
                    "update",
                    "--restart=unless-stopped",
                    *containers.values(),
                ]
            )
            run(["docker", "start", containers[holder]])
            await wait_stack(client)
            final = await snapshot(client, job_id, user_id, candidate_id)
            if not (
                final["outbox_published"]
                and final["processed_jobs"] == 1
                and final["duplicate_recommendations"] == 0
                and final["dead_letter"] == 0
                and final["candidate_present"]
                and final["ranking_status"] == "ready"
                and final["queue"]["consumers"] == 2
            ):
                raise AssertionError(f"fault invariants failed: {final}")
            logs = {
                service: service_logs(prefix, environment, service)
                for service in ("publisher", "worker", "worker-2")
            }
            for service, content in logs.items():
                (output / f"{service}.log").write_text(content)
            result = {
                "mode": mode,
                "project": project,
                "job_id": job_id,
                "killed_service": holder,
                "survivor_service": survivor,
                "before": before,
                "during": during,
                "after_recovery": after,
                "final": final,
                "holder_fault_logged": f"point={mode}" in holder_logs,
                "survivor_redelivery_logged": "redelivered=True" in survivor_logs,
                "verdict": "approved",
            }
            (output / "result.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n"
            )
            return result
    finally:
        compose(
            prefix,
            ["down", "-v", "--remove-orphans"],
            environment,
            check=False,
        )


async def main_async() -> dict[str, Any]:
    if PROFILE not in {"smoke", "full"}:
        raise ValueError("FAULT_DEMO_PROFILE must be smoke or full")
    modes = (
        ["before_process"]
        if PROFILE == "smoke"
        else ["before_process", "after_commit_before_ack"]
    )
    results = []
    for mode in modes:
        results.append(await run_scenario(mode, OUTPUT / mode))
    summary = {"profile": PROFILE, "results": results, "verdict": "approved"}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    return summary


def main() -> None:
    print(json.dumps(asyncio.run(main_async()), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
