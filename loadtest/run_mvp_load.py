"""Executa e valida os perfis Locust da Entrega 1 sem manter dados de teste."""

import asyncio
import csv
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TypedDict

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
EXPECTED_OPERATIONS = {
    "create review",
    "create user",
    "follow user",
    "identify user",
    "like restaurant",
    "read feed",
    "read recommendations",
}
PROFILE = os.environ.get("LOADTEST_PROFILE", "10")
BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000")
RECOMMENDATION_STREAM = os.environ.get(
    "RECOMMENDATION_STREAM", "foodgram:recommendations"
)
RECOMMENDATION_DEAD_LETTER_STREAM = os.environ.get(
    "RECOMMENDATION_DEAD_LETTER_STREAM", "foodgram:recommendations:dead"
)
RECOMMENDATION_CONSUMER_GROUP = os.environ.get(
    "RECOMMENDATION_CONSUMER_GROUP", "recommendation-workers"
)
RUN_TOKEN = str(int(time.time() * 1000))[-9:]
LINE_WIDTH = 104
OPERATION_DETAILS = {
    "create review": ("Criar avaliacao", "POST /reviews"),
    "create user": ("Criar usuario", "POST /users"),
    "follow user": ("Seguir usuario", "POST /follow"),
    "identify user": ("Identificar usuario", "GET /users/by-username/{nome}"),
    "like restaurant": ("Curtir restaurante", "POST /restaurants/{id}/like"),
    "read feed": ("Ler feed", "GET /users/{id}/feed"),
    "read recommendations": ("Ler recomendacoes", "GET /recommendations"),
}


class MvpResult(TypedDict):
    profile: str
    users: int
    duration: str
    metrics: dict[str, dict[str, str]]
    invariants: dict[str, int]


def print_title(title: str) -> None:
    print(f"\n{'=' * LINE_WIDTH}\n{title}\n{'=' * LINE_WIDTH}", flush=True)


def print_step(number: int, total: int, message: str) -> None:
    print(f"[{number}/{total}] {message}", flush=True)


def print_detail(label: str, value: str | int) -> None:
    print(f"      {label:<26} {value}", flush=True)


def print_test_plan(users: int, duration: str) -> None:
    print("\nFLUXO QUE SERA EXERCITADO")
    print("  Usuarios simultaneos")
    print("      -> FastAPI (REST + JSON)")
    print("      -> PostgreSQL (usuarios, follows, likes, reviews e outbox)")
    print("      -> Relay -> Redis Stream -> Consumer")
    print("      -> PostgreSQL (ranking de recomendacoes recalculado)")
    print("\nOPERACOES HTTP DURANTE A CARGA")
    for operation in OPERATION_DETAILS.values():
        label, endpoint = operation
        print(f"  - {label:<22} {endpoint}")
    print("\nCENARIO")
    print(f"  - {users} usuarios virtuais executam essas operacoes por {duration}.")
    print("  - Likes e follows repetidos testam idempotencia por restricao UNIQUE.")
    print("  - Reviews criam eventos na outbox e acionam o worker de recomendacoes.")
    print("  - Ao final, o script consulta PostgreSQL e Redis para validar o estado.")


def run_locust(command: list[str], environment: dict[str, str]) -> None:
    """Exibe a saída bruta do Locust em falhas e mantém o sucesso resumido."""
    completed = subprocess.run(
        command,
        check=False,
        env=environment,
        capture_output=True,
        text=True,
    )
    if completed.returncode == 0:
        return
    print("\nSaida tecnica do Locust (execucao com erro):", file=sys.stderr)
    if completed.stdout:
        print(completed.stdout, file=sys.stderr)
    if completed.stderr:
        print(completed.stderr, file=sys.stderr)
    raise RuntimeError(f"Locust terminou com codigo {completed.returncode}")


def print_metrics(metrics: dict[str, dict[str, str]]) -> None:
    print("\nMETRICAS POR OPERACAO")
    print(
        f"{'Operacao':<23} {'Rota exercitada':<36} "
        f"{'Req.':>6} {'Falhas':>7} {'p95 (ms)':>10}"
    )
    print("-" * 86)
    for name, (label, endpoint) in OPERATION_DETAILS.items():
        item = metrics[name]
        print(
            f"{label:<23} {endpoint:<36} {item['requests']:>6} "
            f"{item['failures']:>7} {item['p95_ms']:>10}"
        )
    print(
        "\nComo ler: p95 e o tempo em que 95% das respostas terminaram "
        "ou foram mais rapidas."
    )


def print_result(result: MvpResult) -> None:
    metrics = result["metrics"]
    invariants = result["invariants"]

    print_title("RESULTADO DO FLUXO COMPLETO")
    print(
        f"Perfil: {result['profile']} | usuarios: {result['users']} | "
        f"duracao: {result['duration']}"
    )
    print_metrics(metrics)
    print("\nVERIFICACOES DE INTEGRIDADE E RECUPERACAO")
    labels = {
        "like_counter_mismatches": (
            "Contadores de curtidas divergentes",
            "like_count deve ser igual ao total real de linhas em likes.",
        ),
        "rating_aggregate_mismatches": (
            "Agregados de avaliacoes divergentes",
            "rating_count e rating_avg devem refletir as reviews salvas.",
        ),
        "duplicate_likes": (
            "Curtidas duplicadas",
            "A restricao UNIQUE deve impedir duas curtidas do mesmo usuario.",
        ),
        "deadlocks_during_run": (
            "Deadlocks durante a carga",
            "O PostgreSQL nao deve detectar espera circular entre transacoes.",
        ),
        "pending_outbox": (
            "Eventos pendentes na outbox",
            "O Relay deve publicar todos os eventos confirmados no banco.",
        ),
        "pending_stream": (
            "Mensagens entregues sem XACK",
            "Nenhuma mensagem entregue pode ficar aguardando confirmacao.",
        ),
        "stream_lag": (
            "Mensagens ainda nao entregues",
            "O consumer group deve ler tudo o que foi publicado no stream.",
        ),
        "dead_letter": (
            "Mensagens na fila de erro",
            "Nenhum job deve esgotar as tentativas de processamento.",
        ),
    }
    for key, (label, explanation) in labels.items():
        value = invariants.get(key, "N/D")
        status = "OK" if value == 0 else "FALHOU"
        print(f"[{status:<6}] {label}: {value}")
        print(f"         {explanation}")
    print(
        "\nVEREDITO: APROVADO - fluxo concorrente finalizou sem falhas ou divergencias."
    )
    print(
        "O resultado zero em outbox, pending, lag e dead-letter prova que a fila "
        "foi completamente drenada."
    )
    print("\nEvidencia tecnica (JSON):")
    print(json.dumps(result, ensure_ascii=False, indent=2))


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
                   OR abs(
                       restaurant.rating_avg - COALESCE(avg(review.rating), 0)
                   ) > 0.01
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


async def stream_backlog(redis: Redis) -> tuple[int, int]:
    try:
        groups = await redis.xinfo_groups(RECOMMENDATION_STREAM)
    except RedisError as error:
        raise RuntimeError(
            "Nao foi possivel consultar o grupo de consumidores no Redis."
        ) from error

    group = next(
        (item for item in groups if item.get("name") == RECOMMENDATION_CONSUMER_GROUP),
        None,
    )
    if group is None:
        raise RuntimeError(
            f"Grupo {RECOMMENDATION_CONSUMER_GROUP} nao encontrado no Redis."
        )
    if group.get("lag") is None:
        raise RuntimeError(
            f"Redis nao informou o lag do grupo {RECOMMENDATION_CONSUMER_GROUP}."
        )
    return int(group.get("pending", 0)), int(group["lag"])


async def wait_for_worker(timeout_seconds: int = 120) -> tuple[int, int, int, int]:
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
            pending_stream, stream_lag = await stream_backlog(redis)
            if pending_outbox == 0 and pending_stream == 0 and stream_lag == 0:
                return 0, 0, 0, int(await redis.xlen(RECOMMENDATION_DEAD_LETTER_STREAM))
            await asyncio.sleep(0.5)
        return (
            int(pending_outbox),
            pending_stream,
            stream_lag,
            int(await redis.xlen(RECOMMENDATION_DEAD_LETTER_STREAM)),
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
                    "p95_ms": row.get("95%", ""),
                }
    return result


def validate_metrics(metrics: dict[str, dict[str, str]]) -> None:
    missing_operations = sorted(EXPECTED_OPERATIONS - metrics.keys())
    if missing_operations:
        raise RuntimeError(
            "Operacoes sem metricas do Locust: " + ", ".join(missing_operations)
        )

    for operation in sorted(EXPECTED_OPERATIONS):
        item = metrics[operation]
        required_fields = {"requests", "failures", "p95_ms"}
        missing_fields = sorted(
            field for field in required_fields if not item.get(field)
        )
        if missing_fields:
            raise RuntimeError(
                f"Metricas incompletas para {operation}: " + ", ".join(missing_fields)
            )
        if int(item["requests"]) < 1:
            raise RuntimeError(f"Nenhuma requisicao executada para {operation}.")
        int(item["failures"])
        float(item["p95_ms"])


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
    print_title("DEMONSTRACAO FCCPD: FLUXO COMPLETO")
    print(f"Perfil: {PROFILE} | usuarios simultaneos: {users} | duracao: {duration}")
    print("O teste cria dados temporarios, executa o fluxo e remove os dados ao final.")
    print_test_plan(users, duration)
    with tempfile.TemporaryDirectory(prefix="foodgram-mvp-") as directory:
        state_path = Path(directory) / "state.json"
        csv_prefix = Path(directory) / "locust"
        print_step(1, 4, "Criando 30 restaurantes e perfis temporarios...")
        restaurant_ids, _ = setup(users, state_path)
        print_detail("Restaurantes criados:", len(restaurant_ids))
        print_detail("Perfis preparados:", users)
        print_detail("Persistencia:", "PostgreSQL via API REST")
        before = asyncio.run(database_snapshot(restaurant_ids))["deadlocks"]
        try:
            print_step(2, 4, "Executando interacoes concorrentes com Locust...")
            print_detail("Usuarios simultaneos:", users)
            print_detail("Duracao da carga:", duration)
            print_detail("API testada:", BACKEND_URL)
            run_locust(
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
                {**os.environ, "LOADTEST_STATE": str(state_path)},
            )
            print_step(3, 4, "Aguardando worker processar eventos de recomendacao...")
            print("      Outbox pendente -> XADD -> Redis Stream -> XREADGROUP")
            print("      Processamento + COMMIT no PostgreSQL -> XACK")
            pending_outbox, pending_stream, stream_lag, dead_letter = asyncio.run(
                wait_for_worker()
            )
            print_detail("Outbox pendente:", pending_outbox)
            print_detail("Mensagens sem XACK:", pending_stream)
            print_detail("Lag do consumer group:", stream_lag)
            print_detail("Fila de erro:", dead_letter)
            print_step(4, 4, "Validando banco, outbox e Redis...")
            print("      Conferindo contadores, medias, duplicidades e deadlocks.")
            print("      Conferindo outbox, mensagens pendentes, lag e dead-letter.")
            snapshot = asyncio.run(database_snapshot(restaurant_ids))
            metrics = parse_metrics(csv_prefix)
            validate_metrics(metrics)
            invariants = {
                **snapshot,
                "pending_outbox": pending_outbox,
                "deadlocks_during_run": snapshot["deadlocks"] - before,
                "pending_stream": pending_stream,
                "stream_lag": stream_lag,
                "dead_letter": dead_letter,
            }
            result: MvpResult = {
                "profile": PROFILE,
                "users": users,
                "duration": duration,
                "metrics": metrics,
                "invariants": invariants,
            }
            failures = sum(int(item["failures"] or 0) for item in metrics.values())
            recommendation_p95 = float(metrics["read recommendations"]["p95_ms"] or 0)
            api_p95 = max(float(item["p95_ms"] or 0) for item in metrics.values())
            invalid = {
                key: value
                for key, value in invariants.items()
                if key
                in {
                    "like_counter_mismatches",
                    "rating_aggregate_mismatches",
                    "duplicate_likes",
                    "deadlocks_during_run",
                    "pending_outbox",
                    "pending_stream",
                    "stream_lag",
                    "dead_letter",
                }
                and value != 0
            }
            if failures or invalid:
                raise RuntimeError(f"carga com falhas: {json.dumps(result)}")
            if PROFILE == "100" and (api_p95 >= 1000 or recommendation_p95 >= 500):
                raise RuntimeError(
                    f"meta de latencia nao atingida: {json.dumps(result)}"
                )
            print_result(result)
        finally:
            asyncio.run(cleanup(restaurant_ids, RUN_TOKEN))
            print("\nLimpeza concluida: dados temporarios removidos.", flush=True)


if __name__ == "__main__":
    main()
