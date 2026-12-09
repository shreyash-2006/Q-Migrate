"""Central orchestration pipeline for Q-MIGRATE."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from backend.ai.council import run_council
from backend.engine.cbom import load_cbom
from backend.engine.diff import graph_diff
from backend.engine.graph import build_graph
from backend.engine.optimizer import naive_plan, optimize
from backend.engine.risk import score_channels
from backend.engine.rules import validate_plan, validate_policies
from backend.sandbox.runner import CHANNEL_TARGETS, run_handshake
from backend.sandbox.txgen import generate_transactions, run_transactions
from backend.schemas import (
    Channel,
    HandshakeResult,
    Policy,
    RiskResult,
    ScenarioResult,
    TxResult,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
LAST_RUN_PATH = ROOT_DIR / "data" / "results" / "last_run.json"


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * p
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(ordered[lo], 2)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo), 2)


def _client_groups_for_channel(ch: Channel, server_mode: str) -> tuple[str, str, str]:
    """Return (client_groups, server_groups, cert_mode) for a channel under a mode."""
    if server_mode == "classical":
        return "X25519", "X25519", "classical"
    if server_mode == "exception":
        return "X25519", "X25519", "classical"
    if server_mode == "hybrid_only":
        client_g = "X25519" if ch.client_capability == "legacy_only" else "X25519MLKEM768"
        cert = "classical" if ch.client_capability == "legacy_only" else "pq"
        return client_g, "X25519MLKEM768", cert
    # hybrid_preferred
    client_g = "X25519" if ch.client_capability == "legacy_only" else "X25519MLKEM768:X25519"
    cert = "classical" if ch.client_capability == "legacy_only" else "pq"
    return client_g, "X25519MLKEM768:X25519", cert


def _run_channel_handshakes(
    channels: list[Channel],
    modes_by_channel: dict[str, str],
    sandbox_mode: Optional[str] = None,
) -> list[HandshakeResult]:
    results: list[HandshakeResult] = []
    for ch in channels:
        mode = modes_by_channel.get(ch.id, "classical")
        client_g, server_g, cert_mode = _client_groups_for_channel(ch, mode)
        target_svc, _ = CHANNEL_TARGETS.get(ch.id, (ch.target, ch.client_capability))
        res = run_handshake(
            channel_id=ch.id,
            client_groups=client_g,
            server_target=f"{target_svc}:8443",
            server_groups=server_g,
            cert_mode=cert_mode,
            mode=sandbox_mode,
        )
        results.append(res)
    return results


def _build_scenario_result(
    name: str,
    handshakes: list[HandshakeResult],
    risks: list[RiskResult],
    tx_result: Optional[TxResult],
) -> ScenarioResult:
    risk_map = {r.channel_id: r.risk_score for r in risks}
    total_risk = sum(risk_map.values()) or 1.0

    succeeded = sum(1 for h in handshakes if h.success)
    success_rate = round(succeeded / len(handshakes), 4) if handshakes else 0.0

    hybrid_risk = sum(
        risk_map.get(h.channel_id, 0.0)
        for h in handshakes
        if h.success and h.negotiated_group and "MLKEM" in h.negotiated_group.upper()
    )
    quantum_safe_fraction = round(hybrid_risk / total_risk, 4)
    residual_risk = round(total_risk - hybrid_risk, 2)
    downtime_events = sum(1 for h in handshakes if not h.success)

    return ScenarioResult(
        name=name,  # type: ignore[arg-type]
        handshake_success_rate=success_rate,
        quantum_safe_fraction=quantum_safe_fraction,
        residual_risk=residual_risk,
        downtime_events=downtime_events,
        tx=tx_result,
    )


def _latency_summary(handshakes: list[HandshakeResult]) -> dict[str, float]:
    latencies = [h.latency_ms for h in handshakes if h.latency_ms is not None]
    return {
        "p50_ms": _percentile(latencies, 0.50),
        "p95_ms": _percentile(latencies, 0.95),
        "mean_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
    }


def run_pipeline(
    z_years: float = 10.0,
    budget_per_phase: int = 6,
    phases: int = 4,
    tx_count: int = 200,
    tamper_rate: float = 0.05,
    use_ai_fallback: bool = False,
    sandbox_mode: Optional[str] = None,
    save_cache: bool = True,
) -> dict[str, Any]:
    """Execute the full Q-MIGRATE pipeline across classical, naive, and optimized scenarios."""
    # 1. Load CBOM, build graph, score risk
    services, channels = load_cbom()
    graph = build_graph(services, channels)
    risks = score_channels(channels, services, graph, z_years=z_years)

    graph_summary = {
        "services": len(services),
        "channels": [
            {
                "id": c.id,
                "source": c.source,
                "target": c.target,
                "client_capability": c.client_capability,
                "prerequisites": c.prerequisites,
            }
            for c in channels
        ],
    }

    # Pre-generate one signed ML-DSA-65 transaction batch if tx_count > 0
    # Wait: run_transactions signs & verifies when called; here we pass pre-signed batch
    # via txgen when needed? Keep run_transactions clean by calling it directly per scenario.
    # 2. Scenario A: Classical baseline
    classical_modes = {c.id: "classical" for c in channels}
    hs_classical = _run_channel_handshakes(
        channels, classical_modes, sandbox_mode=sandbox_mode
    )
    tx_classical = run_transactions(
        count=tx_count, tamper_rate=tamper_rate, seed=42, channel_handshakes=hs_classical
    )
    scen_classical = _build_scenario_result(
        "classical", hs_classical, risks, tx_classical
    )

    # 3. Scenario B: Naive hybrid_only across all channels
    naive = naive_plan(channels)
    naive_modes = {c.id: "hybrid_only" for c in channels}
    hs_naive = _run_channel_handshakes(
        channels, naive_modes, sandbox_mode=sandbox_mode
    )
    tx_naive = run_transactions(
        count=tx_count, tamper_rate=tamper_rate, seed=42, channel_handshakes=hs_naive
    )
    scen_naive = _build_scenario_result("naive_hybrid", hs_naive, risks, tx_naive)

    # 4. Run AI Council using Scenario B's failing handshakes
    failing_hs = [h for h in hs_naive if not h.success]
    council_res = run_council(
        risks=risks,
        graph_summary=graph_summary,
        failing_handshakes=failing_hs,
        validator=lambda policies: validate_policies(policies, channels, risks),
        use_fallback=use_ai_fallback,
    )

    # 5. Run CP-SAT optimizer and validate plan + council policies
    opt_plan = optimize(
        channels, risks, budget_per_phase=budget_per_phase, phases=phases
    )
    policy_violations = validate_policies(council_res.final_policies, channels, risks)
    plan_violations = validate_plan(opt_plan, channels)
    diff = graph_diff(services, channels, council_res.final_policies, risks=risks)

    # 6. Scenario C: Optimized phase-by-phase rollout
    policy_by_id = {p.channel_id: p for p in council_res.final_policies}
    active_modes: dict[str, str] = {c.id: "classical" for c in channels}
    phase_handshakes: list[dict[str, Any]] = []
    for step in opt_plan.steps:
        for cid in step.channel_ids:
            pol = policy_by_id.get(cid)
            active_modes[cid] = pol.mode if pol else "hybrid_preferred"
        step_hs = _run_channel_handshakes(
            channels, active_modes, sandbox_mode=sandbox_mode
        )
        phase_handshakes.append(
            {
                "phase": step.phase,
                "migrated_channels": step.channel_ids,
                "effort": step.effort,
                "handshakes": [h.model_dump() for h in step_hs],
                "all_succeeded": all(h.success for h in step_hs),
            }
        )

    for uid in opt_plan.unmigrated:
        pol = policy_by_id.get(uid)
        active_modes[uid] = pol.mode if pol else "exception"

    hs_optimized = _run_channel_handshakes(
        channels, active_modes, sandbox_mode=sandbox_mode
    )
    tx_optimized = run_transactions(
        count=tx_count, tamper_rate=tamper_rate, seed=42, channel_handshakes=hs_optimized
    )
    scen_optimized = _build_scenario_result(
        "optimized", hs_optimized, risks, tx_optimized
    )

    output: dict[str, Any] = {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "z_years": z_years,
        "budget_per_phase": budget_per_phase,
        "phases": phases,
        "scenarios": [
            scen_classical.model_dump(),
            scen_naive.model_dump(),
            scen_optimized.model_dump(),
        ],
        "risks": [r.model_dump() for r in risks],
        "naive_plan": naive.model_dump(),
        "plan": opt_plan.model_dump(),
        "policies": [p.model_dump() for p in council_res.final_policies],
        "rule_violations": [v.model_dump() for v in policy_violations],
        "plan_violations": [v.model_dump() for v in plan_violations],
        "council": council_res.model_dump(),
        "diff": diff,
        "handshakes": {
            "classical": [h.model_dump() for h in hs_classical],
            "naive_hybrid": [h.model_dump() for h in hs_naive],
            "optimized": [h.model_dump() for h in hs_optimized],
        },
        "phase_rollout": phase_handshakes,
        "latency_stats": {
            "classical": _latency_summary(hs_classical),
            "naive_hybrid": _latency_summary(hs_naive),
            "optimized": _latency_summary(hs_optimized),
        },
    }

    if save_cache:
        LAST_RUN_PATH.parent.mkdir(parents=True, exist_ok=True)
        LAST_RUN_PATH.write_text(json.dumps(output, indent=2), encoding="utf-8")

    return output


if __name__ == "__main__":
    res = run_pipeline(tx_count=40, tamper_rate=0.05)
    print(json.dumps({"scenarios": res["scenarios"], "plan": res["plan"]}, indent=2))
