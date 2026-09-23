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
LINE_WIDTH = 88


class LikeResult(TypedDict):
    mode: str
    expected_distinct_likes: int
    like_count: int
    unique_like_rows: int
    metrics: dict[str, str]


def print_title(title: str) -> None:
    print(f"\n{'=' * LINE_WIDTH}\n{title}\n{'=' * LINE_WIDTH}", flush=True)


def print_step(number: int, total: int, message: str) -> None:
    print(f"[{number}/{total}] {message}", flush=True)


def print_detail(label: str, value: str | int) -> None:
    print(f"      {label:<24} {value}", flush=True)


def print_operation(restaurant_id: int) -> None:
    print("\n      Requisicao enviada por cada usuario:")
    if MODE == "safe":
        print_detail("Endpoint:", f"POST /restaurants/{restaurant_id}/like")
        print_detail("Payload:", '{"user_id": <id do usuario>}')
        print("\n      Protecoes executadas na mesma transacao:")
        print("        1. INSERT INTO likes (...) ON CONFLICT DO NOTHING")
        print("           Impede que o mesmo usuario curta o restaurante duas vezes.")
        print("        2. UPDATE restaurants")
        print("           SET like_count = like_count + 1")
        print("           WHERE id = <restaurant_id>")
        print("           O PostgreSQL incrementa o valor de forma atomica.")
    else:
        print_detail("Endpoint:", f"POST /restaurants/{restaurant_id}/unsafe-like")
        print_detail("Payload:", '{"user_id": <id do usuario>}')
        print("\n      Sequencia propositalmente insegura:")
        print("        1. SELECT like_count FROM restaurants WHERE id = <id>")
        print("        2. A aplicacao calcula: valor_lido + 1")
        print("        3. UPDATE restaurants SET like_count = <novo_valor>")
        print(
            "           Requisicoes podem ler o mesmo valor e sobrescrever "
            "umas as outras."
        )

    print("\n      Como a simultaneidade e criada:")
    print(
        "        O Locust prepara um usuario por requisicao e libera todos juntos "
        "por uma barreira."
    )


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

    print_title("RESULTADO E INTERPRETACAO")
    print_detail("Modo testado:", result["mode"])
    print_detail("Likes esperados:", expected)
    print_detail("Linhas na tabela likes:", distinct_likes)
    print_detail("Contador do restaurante:", like_count)
    print_detail("Falhas HTTP:", metrics.get("failure_count", "N/D"))
    print_detail("Latencia p95:", f"{metrics.get('p95_ms', 'N/D')} ms")

    print("\nLeitura da evidencia:")
    print(
        f"  - A tabela likes registrou {distinct_likes} curtida(s) distinta(s); "
        "as requisicoes chegaram ao banco."
    )
    if result["mode"] == "safe":
        print(f"  - O contador terminou em {like_count}, exatamente o total esperado.")
        print("  - Nenhuma atualizacao foi perdida durante a concorrencia.")
        print("\nVEREDITO: APROVADO - atualizacao atomica preservou todos os likes.")
    else:
        print(
            f"  - O contador terminou em {like_count}, embora existam "
            f"{distinct_likes} linhas de like."
        )
        print(
            f"  - Diferenca observada: {lost_updates} atualizacao(oes) perdida(s) "
            "por sobrescrita."
        )
        print(
            "\nVEREDITO: CONDICAO DE CORRIDA REPRODUZIDA - "
            f"{lost_updates} atualizacao(oes) se perdeu(ram) no contador."
        )
    print("\np95 indica que 95% das respostas terminaram nesse tempo ou mais rapido.")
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
    print(
        "Comparacao principal: linhas reais na tabela likes x contador salvo "
        "no restaurante."
    )
    with tempfile.TemporaryDirectory(prefix="foodgram-like-") as directory:
        state_path = Path(directory) / "state.json"
        csv_prefix = Path(directory) / "locust"
        print_step(1, 4, "Preparando dados isolados para a demonstracao...")
        restaurant_id, user_ids = prepare(state_path)
        print_detail("Restaurante temporario:", f"#{restaurant_id}")
        print_detail("Usuarios temporarios:", len(user_ids))
        target = BACKEND_URL if MODE == "safe" else UNSAFE_URL
        environment = {
            **os.environ,
            "LOADTEST_MODE": MODE,
            "LOADTEST_STATE": str(state_path),
        }
        try:
            print_step(2, 4, "Mostrando a operacao que sera testada...")
            print_operation(restaurant_id)
            print_step(3, 4, "Disparando as requisicoes simultaneas com Locust...")
            print_detail("Destino:", target)
            print_detail("Requisicoes esperadas:", USERS)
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
            print_step(4, 4, "Consultando a evidencia final no PostgreSQL...")
            print("      SELECT like_count FROM restaurants WHERE id = <id>")
            print("      SELECT count(*) FROM likes WHERE restaurant_id = <id>")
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
