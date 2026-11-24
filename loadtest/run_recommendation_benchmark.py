"""Reproducible CPU benchmark for the production recommendation scorer."""

import asyncio
import cProfile
import hashlib
import io
import json
import os
import platform
import pstats
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.recommendations.engine import (
    RecommendationSnapshot,
    RestaurantSnapshot,
    ScoredRecommendation,
    UserSnapshot,
    score_all_recommendations,
    score_recommendation_chunk,
)

PROFILES = {
    "smoke": {"users": 12, "restaurants": 30, "ratings": 6, "repetitions": 1},
    "full": {"users": 240, "restaurants": 600, "ratings": 40, "repetitions": 5},
}


def build_snapshot(
    users: int, restaurants: int, ratings: int
) -> RecommendationSnapshot:
    neighborhoods = ("Centro", "Norte", "Sul", "Leste")
    cuisines = ("regional", "italiana", "japonesa", "vegetariana", "mexicana")
    user_rows = tuple(
        UserSnapshot(id=index + 1, home_neighborhood=neighborhoods[index % 4])
        for index in range(users)
    )
    restaurant_rows = tuple(
        RestaurantSnapshot(
            id=index + 1,
            cuisine=cuisines[index % len(cuisines)],
            price_range=index % 4 + 1,
            neighborhood=neighborhoods[(index * 3) % 4],
            rating_avg=round(1 + ((index * 37) % 401) / 100, 2),
            rating_count=(index * 17) % 80 + 1,
        )
        for index in range(restaurants)
    )
    shared_pool = min(restaurants, max(ratings * 3, 12))
    review_rows = tuple(
        (
            user_id,
            1 + ((user_id * 7 + offset * 13) % shared_pool),
            1 + ((user_id * 11 + offset * 3) % 5),
        )
        for user_id in range(1, users + 1)
        for offset in range(ratings)
    )
    return RecommendationSnapshot(
        users=user_rows,
        restaurants=restaurant_rows,
        reviews=review_rows,
    )


def result_digest(results: dict[int, list[ScoredRecommendation]]) -> str:
    serializable = [
        [
            user_id,
            [
                [
                    item.restaurant_id,
                    item.total_score,
                    item.factors,
                    item.contributions,
                    item.explanation,
                ]
                for item in results[user_id]
            ],
        ]
        for user_id in sorted(results)
    ]
    encoded = json.dumps(
        serializable, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def parse_processes(profile: str) -> list[int]:
    configured = os.environ.get("PARALLEL_BENCHMARK_PROCESSES")
    values = (
        configured.split(",")
        if configured
        else (["1", "2"] if profile == "smoke" else ["1", "2", "4", "8", "12", "24"])
    )
    processes = [int(value) for value in values]
    if not processes or any(value < 1 or value > 32 for value in processes):
        raise ValueError("process counts must be between 1 and 32")
    if 1 not in processes:
        raise ValueError("process counts must include the sequential baseline 1")
    return list(dict.fromkeys(processes))


async def measure(
    snapshot: RecommendationSnapshot, process_count: int, repetitions: int
) -> tuple[list[float], str]:
    executor = (
        ProcessPoolExecutor(max_workers=process_count, mp_context=get_context("spawn"))
        if process_count > 1
        else None
    )
    try:
        await score_all_recommendations(
            snapshot, process_count=process_count, executor=executor
        )
        timings: list[float] = []
        digest = ""
        for _ in range(repetitions):
            started = time.perf_counter()
            results = await score_all_recommendations(
                snapshot, process_count=process_count, executor=executor
            )
            timings.append(time.perf_counter() - started)
            digest = result_digest(results)
        return timings, digest
    finally:
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)


def profile_sequential(snapshot: RecommendationSnapshot) -> str:
    profiler = cProfile.Profile()
    user_ids = tuple(user.id for user in snapshot.users)
    profiler.enable()
    score_recommendation_chunk(snapshot, user_ids, 20)
    profiler.disable()
    output = io.StringIO()
    pstats.Stats(profiler, stream=output).sort_stats("cumulative").print_stats(15)
    return output.getvalue()


async def run() -> dict[str, object]:
    profile = os.environ.get("PARALLEL_BENCHMARK_PROFILE", "smoke")
    if profile not in PROFILES:
        raise ValueError(f"unknown benchmark profile: {profile}")
    configuration = dict(PROFILES[profile])
    repetitions = int(
        os.environ.get(
            "PARALLEL_BENCHMARK_REPETITIONS", str(configuration["repetitions"])
        )
    )
    if repetitions < 1:
        raise ValueError("repetitions must be positive")
    snapshot = build_snapshot(
        configuration["users"],
        configuration["restaurants"],
        configuration["ratings"],
    )
    process_counts = parse_processes(profile)
    measurements: list[dict[str, object]] = []
    expected_digest: str | None = None
    baseline = 0.0
    for process_count in process_counts:
        timings, digest = await measure(snapshot, process_count, repetitions)
        if expected_digest is None:
            expected_digest = digest
        elif digest != expected_digest:
            raise RuntimeError(f"result mismatch with {process_count} processes")
        median = statistics.median(timings)
        if process_count == 1:
            baseline = median
        measurements.append(
            {
                "processes": process_count,
                "seconds": timings,
                "minimum_seconds": min(timings),
                "median_seconds": median,
                "maximum_seconds": max(timings),
                "digest": digest,
            }
        )
    if baseline <= 0:
        raise RuntimeError("sequential baseline was not measured")
    for item in measurements:
        speedup = baseline / float(item["median_seconds"])
        item["speedup"] = speedup
        item["efficiency"] = speedup / int(item["processes"])

    best_speedup = max(float(item["speedup"]) for item in measurements)
    result: dict[str, object] = {
        "profile": profile,
        "dataset": configuration,
        "repetitions": repetitions,
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "logical_cpus": os.cpu_count(),
        },
        "measurements": measurements,
        "best_speedup": best_speedup,
        "profile_top_cumulative": profile_sequential(snapshot),
    }
    if profile == "full" and best_speedup < 1.10:
        raise RuntimeError(
            f"parallel speedup {best_speedup:.3f} did not reach the required 1.10"
        )
    return result


def main() -> None:
    result = asyncio.run(run())
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    print(rendered)
    output = os.environ.get("PARALLEL_BENCHMARK_OUTPUT")
    if output:
        Path(output).write_text(rendered + "\n")


if __name__ == "__main__":
    main()
