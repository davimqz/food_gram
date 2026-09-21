"""Executa uma comparação reproduzível entre curtidas inseguras e de produção."""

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

ROOT = Path(__file__).resolve().parents[1]
MODE = os.environ.get("LOADTEST_MODE", "safe")
USERS = int(os.environ.get("LOADTEST_USERS", "20"))
RUN_TIME = os.environ.get("LOADTEST_DURATION", "20s")
BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000")
UNSAFE_URL = os.environ.get("UNSAFE_URL", "http://127.0.0.1:8001")
RUN_ID = f"{MODE}-{int(time.time() * 1000)}"
RUN_TOKEN = str(int(time.time() * 1000))[-9:]


class LikeResult(TypedDict):
    mode: str
    expected_distinct_likes: int
    like_count: int
    unique_like_rows: int
    metrics: dict[str, str]


def print_title(title: str) -> None:
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}", flush=True)


def print_step(number: int, total: int, message: str) -> None:
    print(f"[{number}/{total}] {message}", flush=True)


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


def print_result(result: LikeResult) -> None:
    metrics = result["metrics"]
    expected = result["expected_distinct_likes"]
    like_count = result["like_count"]
    distinct_likes = result["unique_like_rows"]
    lost_updates = distinct_likes - like_count

    print_title("RESULTADO DA DEMONSTRACAO")
    print(f"Modo:                    {result['mode']}")
    print(f"Likes distintos esperados: {expected}")
    print(f"Linhas unicas em likes:  {distinct_likes}")
    print(f"Contador no restaurante: {like_count}")
    print(f"Falhas HTTP:             {metrics.get('failure_count', 'N/D')}")
    print(f"Latencia p95 (ms):       {metrics.get('p95_ms', 'N/D')}")
    if result["mode"] == "safe":
        print("\nVEREDITO: APROVADO - atualizacao atomica preservou todos os likes.")
    else:
        print(
            "\nVEREDITO: CONDICAO DE CORRIDA REPRODUZIDA - "
            f"{lost_updates} atualizacao(oes) se perdeu(ram) no contador."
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
                    "p95_ms": row.get("95%", ""),
                }
    return {}


def validate_metrics(metrics: dict[str, str]) -> None:
    required_fields = {"request_count", "failure_count", "p95_ms"}
    missing_fields = sorted(
        field for field in required_fields if not metrics.get(field)
    )
    if missing_fields:
        raise RuntimeError(
            "Metricas do Locust ausentes ou incompletas: " + ", ".join(missing_fields)
        )

    request_count = int(metrics["request_count"])
    failure_count = int(metrics["failure_count"])
    float(metrics["p95_ms"])
    if request_count != USERS:
        raise RuntimeError(
            f"Locust executou {request_count} likes; eram esperados {USERS}."
        )
    if failure_count != 0:
        raise RuntimeError(f"Locust registrou {failure_count} falha(s) HTTP.")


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
    print_title("DEMONSTRACAO DE CONCORRENCIA: CURTIDAS")
    print(f"Modo: {MODE} | Usuarios simultaneos: {USERS} | Duracao: {RUN_TIME}")
    if MODE == "safe":
        print("Objetivo: confirmar que o contador atomico nao perde atualizacoes.")
    else:
        print("Objetivo: reproduzir uma condicao de corrida de forma controlada.")
    with tempfile.TemporaryDirectory(prefix="foodgram-like-") as directory:
        state_path = Path(directory) / "state.json"
        csv_prefix = Path(directory) / "locust"
        print_step(1, 3, "Criando restaurante e usuarios temporarios...")
        restaurant_id, user_ids = prepare(state_path)
        print(
            f"      Restaurante temporario: #{restaurant_id} | usuarios: {len(user_ids)}"
        )
        target = BACKEND_URL if MODE == "safe" else UNSAFE_URL
        environment = {
            **os.environ,
            "LOADTEST_MODE": MODE,
            "LOADTEST_STATE": str(state_path),
        }
        try:
            print_step(2, 3, "Executando requisicoes concorrentes com Locust...")
            run_locust(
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
                environment,
            )
            print_step(3, 3, "Conferindo contador e registros unicos no PostgreSQL...")
            observed = asyncio.run(inspect(restaurant_id))
            metrics = locust_metrics(csv_prefix)
            validate_metrics(metrics)
            result: LikeResult = {
                "mode": MODE,
                "expected_distinct_likes": USERS,
                "like_count": observed["like_count"],
                "unique_like_rows": observed["unique_like_rows"],
                "metrics": metrics,
            }
            if observed["unique_like_rows"] != USERS:
                raise RuntimeError(f"linhas unicas incorretas: {json.dumps(result)}")
            if MODE == "safe" and observed["like_count"] != USERS:
                raise RuntimeError(f"contador seguro incorreto: {json.dumps(result)}")
            if MODE == "unsafe" and observed["like_count"] >= USERS:
                raise RuntimeError(f"lost update nao observado: {json.dumps(result)}")
            print_result(result)
        finally:
            cleanup(restaurant_id, user_ids)
            print("\nLimpeza concluida: dados temporarios removidos.", flush=True)


if __name__ == "__main__":
    main()
