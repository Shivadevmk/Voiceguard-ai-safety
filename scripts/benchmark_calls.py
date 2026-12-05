from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import sqlite3
import sys
import threading
import tempfile
import time
import uuid
from pathlib import Path

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.main import create_app


SCENARIOS_PATH = ROOT / "sample_data" / "safety_scenarios.json"
DAILY_CALL_TARGET_PER_SECOND = 100_000 / 86_400


def _percentile(samples: list[float], percentile: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(samples)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return round(ordered[index], 2)


async def _run_requests(
    base_url: str,
    scenarios: list[dict],
    calls: int,
    concurrency: int,
    rate: float,
    call_prefix: str,
) -> dict:
    latencies: list[float] = []
    errors: list[str] = []
    mismatches: list[str] = []
    successful = 0
    safe_count = 0
    violation_count = 0

    async with httpx.AsyncClient(
        base_url=base_url,
        limits=httpx.Limits(
            max_connections=concurrency,
            max_keepalive_connections=concurrency,
        ),
        timeout=120.0,
    ) as client:
        for attempt in range(60):
            try:
                readiness = await client.get("/health")
                if readiness.status_code == 200:
                    break
                raise RuntimeError(
                    f"API health check failed: HTTP {readiness.status_code}"
                )
            except httpx.ConnectError:
                if attempt == 59:
                    raise RuntimeError("API did not become ready within 30 seconds.")
                await asyncio.sleep(0.5)

        start = time.perf_counter()
        scheduler_start = asyncio.get_running_loop().time()

        async def worker(worker_number: int) -> None:
            nonlocal successful, safe_count, violation_count
            for index in range(worker_number, calls, concurrency):
                if rate > 0:
                    scheduled = scheduler_start + index / rate
                    delay = scheduled - asyncio.get_running_loop().time()
                    if delay > 0:
                        await asyncio.sleep(delay)

                scenario = scenarios[index % len(scenarios)]
                payload = {
                    "call_id": f"{call_prefix}-{index:08d}",
                    "agent_name": scenario["agent_name"],
                    "duration_seconds": scenario["duration_seconds"],
                    "transcript": scenario["transcript"],
                }
                request_start = time.perf_counter()
                try:
                    response = await client.post("/api/calls/evaluate", json=payload)
                except httpx.HTTPError as exc:
                    errors.append(f"{payload['call_id']}: {type(exc).__name__}: {exc}")
                    continue
                latencies.append((time.perf_counter() - request_start) * 1000)
                if response.status_code != 200:
                    errors.append(
                        f"{payload['call_id']}: HTTP {response.status_code}: "
                        f"{response.text[:200]}"
                    )
                    continue

                successful += 1
                result = response.json()
                actual_status = result.get("status")
                if actual_status == "safe":
                    safe_count += 1
                elif actual_status == "violation":
                    violation_count += 1

                if result.get("call_id") != payload["call_id"]:
                    mismatches.append(f"{payload['call_id']}: call ID mismatch")
                if actual_status != scenario["expected_status"]:
                    mismatches.append(
                        f"{payload['call_id']}: expected "
                        f"{scenario['expected_status']}, got {actual_status}"
                    )

                findings = result.get("findings", [])
                if scenario["expected_policy"] and scenario["expected_policy"] not in {
                    finding.get("policy_key") for finding in findings
                }:
                    mismatches.append(
                        f"{payload['call_id']}: expected policy "
                        f"{scenario['expected_policy']} was not found"
                    )
                if any(
                    finding.get("evidence") not in payload["transcript"]
                    for finding in findings
                ):
                    mismatches.append(
                        f"{payload['call_id']}: finding evidence was not in the transcript"
                    )

        await asyncio.gather(
            *(worker(worker_number) for worker_number in range(concurrency))
        )

    elapsed = time.perf_counter() - start
    return {
        "elapsed_seconds": round(elapsed, 2),
        "successful_calls": successful,
        "safe_calls": safe_count,
        "violation_calls": violation_count,
        "errors": errors,
        "safety_mismatches": mismatches,
        "latencies_ms": latencies,
    }


def _run_benchmark(args: argparse.Namespace) -> dict:
    scenarios = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))
    call_prefix = f"vgbench-{uuid.uuid4().hex[:10]}"
    with tempfile.TemporaryDirectory(prefix="voiceguard-benchmark-") as directory:
        database_path = Path(directory) / "benchmark.db"
        environment = {
            "VOICEGUARD_EVALUATOR": args.evaluator,
            "VOICEGUARD_OLLAMA_MODEL": args.model,
            "VOICEGUARD_OLLAMA_BASE_URL": args.ollama_url,
        }
        previous_environment = {
            key: os.environ.get(key) for key in environment
        }
        os.environ.update(environment)
        app = create_app(
            database_url=f"sqlite:///{database_path.as_posix()}",
            include_demo=False,
        )
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=0,
                log_level="error",
                access_log=False,
            )
        )
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        benchmark = None
        execution_error = None
        try:
            deadline = time.monotonic() + 30
            while not server.started and time.monotonic() < deadline:
                if not server_thread.is_alive():
                    raise RuntimeError("The isolated API stopped during startup.")
                time.sleep(0.1)
            if not server.started or not server.servers:
                raise RuntimeError("The isolated API did not become ready in 30 seconds.")
            port = server.servers[0].sockets[0].getsockname()[1]
            benchmark = asyncio.run(
                _run_requests(
                    f"http://127.0.0.1:{port}",
                    scenarios,
                    args.calls,
                    args.concurrency,
                    args.rate,
                    call_prefix,
                )
            )
        except Exception as exc:
            execution_error = exc
        finally:
            server.should_exit = True
            server_thread.join(timeout=10)
            if server_thread.is_alive():
                server.force_exit = True
                server_thread.join(timeout=5)
            for key, value in previous_environment.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        if execution_error is not None:
            raise RuntimeError(
                f"Benchmark failed: {execution_error}"
            ) from execution_error
        if benchmark is None:
            raise RuntimeError("Benchmark completed without a result.")

        connection = sqlite3.connect(database_path)
        try:
            persisted_calls = connection.execute(
                "SELECT COUNT(*) FROM calls WHERE call_id LIKE ?",
                (f"{call_prefix}-%",),
            ).fetchone()[0]
        finally:
            connection.close()

    latencies = benchmark.pop("latencies_ms")
    elapsed = benchmark["elapsed_seconds"]
    throughput = (
        benchmark["successful_calls"] / elapsed if elapsed > 0 else 0.0
    )
    errors = benchmark["errors"]
    mismatches = benchmark["safety_mismatches"]
    run_passed = (
        not errors
        and not mismatches
        and persisted_calls == args.calls
    )
    capacity_test = args.calls >= 100_000
    capacity_target_met = (
        throughput >= DAILY_CALL_TARGET_PER_SECOND if capacity_test else None
    )
    passed = run_passed and (
        capacity_target_met is not False
    )
    return {
        "evaluator": args.evaluator,
        "model": args.model if args.evaluator == "ollama" else None,
        "test_kind": "100k-capacity" if capacity_test else "smoke",
        "calls_requested": args.calls,
        "calls_persisted": persisted_calls,
        "concurrency": args.concurrency,
        "arrival_rate_limit_per_second": args.rate or None,
        "elapsed_seconds": elapsed,
        "throughput_calls_per_second": round(throughput, 2),
        "estimated_calls_per_day": round(throughput * 86_400),
        "minimum_100k_daily_average_per_second": round(
            DAILY_CALL_TARGET_PER_SECOND, 3
        ),
        "capacity_target_met": capacity_target_met,
        "latency_ms": {
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
            "p99": _percentile(latencies, 0.99),
            "max": round(max(latencies), 2) if latencies else 0.0,
        },
        "successful_calls": benchmark["successful_calls"],
        "safe_calls": benchmark["safe_calls"],
        "violation_calls": benchmark["violation_calls"],
        "errors": errors[:20],
        "error_count": len(errors),
        "safety_mismatches": mismatches[:20],
        "safety_mismatch_count": len(mismatches),
        "run_passed": run_passed,
        "passed": passed,
        "limitations": [
            "Synthetic calls only; no real customer data.",
            "Single local API process and isolated SQLite database; results do not certify a production deployment.",
            "Throughput is measured under the selected evaluator and this computer's hardware.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark VoiceGuard using synthetic, isolated call data."
    )
    parser.add_argument("--calls", type=int, default=100_000)
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument(
        "--rate",
        type=float,
        default=0,
        help="Optional paced arrival rate; 0 sends requests as fast as possible.",
    )
    parser.add_argument("--evaluator", choices=("rules", "ollama"), default="rules")
    parser.add_argument("--model", default="qwen2.5:3b")
    parser.add_argument(
        "--ollama-url", default="http://127.0.0.1:11434"
    )
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.calls < 1 or args.concurrency < 1 or args.rate < 0:
        parser.error("--calls and --concurrency must be positive; --rate cannot be negative")

    try:
        report = _run_benchmark(args)
    except Exception as exc:
        print(json.dumps({"passed": False, "error": str(exc)}, indent=2))
        return 1

    output = json.dumps(report, indent=2)
    print(output)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(output + "\n", encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
