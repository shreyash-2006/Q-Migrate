"""Reproducible multi-run benchmark suite for Q-MIGRATE (Section 12)."""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
from datetime import datetime, timezone
from pathlib import Path

from backend.orchestrator import run_pipeline
from backend.sandbox.runner import get_openssl_version

ROOT_DIR = Path(__file__).resolve().parents[1]
OUT_PATH = ROOT_DIR / "data" / "results" / "benchmarks.json"


def _mean_std(values: list[float]) -> dict[str, float]:
    if not values:
        return {"mean": 0.0, "stdev": 0.0}
    mean_v = statistics.mean(values)
    std_v = statistics.stdev(values) if len(values) > 1 else 0.0
    return {"mean": round(mean_v, 4), "stdev": round(std_v, 4)}


def machine_specs() -> dict[str, object]:
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "unknown",
        "cpu_count": os.cpu_count(),
        "python_version": platform.python_version(),
        "openssl_version": get_openssl_version(),
    }


def run_benchmarks(runs: int = 5, tx_count: int = 200, z_years: float = 10.0) -> dict:
    """Run all three scenarios `runs` times and compute mean/stdev metrics."""
    per_scenario: dict[str, list[dict]] = {
        "classical": [],
        "naive_hybrid": [],
        "optimized": [],
    }

    for i in range(runs):
        res = run_pipeline(
            z_years=z_years,
            budget_per_phase=6,
            phases=4,
            tx_count=tx_count,
            tamper_rate=0.05,
            use_ai_fallback=True,
            save_cache=(i == runs - 1),
        )
        lat_stats = res["latency_stats"]
        for scen in res["scenarios"]:
            name = scen["name"]
            per_scenario[name].append(
                {
                    "handshake_success_rate": scen["handshake_success_rate"],
                    "quantum_safe_fraction": scen["quantum_safe_fraction"],
                    "residual_risk": scen["residual_risk"],
                    "downtime_events": scen["downtime_events"],
                    "latency_p50_ms": lat_stats[name]["p50_ms"],
                    "latency_p95_ms": lat_stats[name]["p95_ms"],
                    "tx_committed": scen["tx"]["committed"] if scen["tx"] else 0,
                    "tx_rejected_bad_sig": (
                        scen["tx"]["rejected_bad_signature"] if scen["tx"] else 0
                    ),
                    "tx_failed_conn": (
                        scen["tx"]["failed_connection"] if scen["tx"] else 0
                    ),
                }
            )

    summary: dict[str, dict] = {}
    for name, records in per_scenario.items():
        keys = list(records[0].keys())
        summary[name] = {
            k: _mean_std([float(r[k]) for r in records]) for k in keys
        }

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "runs_per_scenario": runs,
        "tx_count_per_run": tx_count,
        "z_years": z_years,
        "machine_specs": machine_specs(),
        "summary": summary,
        "raw_runs": per_scenario,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Q-MIGRATE benchmark suite.")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--tx-count", type=int, default=200)
    parser.add_argument("--z", type=float, default=10.0)
    args = parser.parse_args()

    out = run_benchmarks(runs=args.runs, tx_count=args.tx_count, z_years=args.z)
    print(json.dumps(out["summary"], indent=2))
