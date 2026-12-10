"""Central orchestration pipeline for Q-MIGRATE."""

from __future__ import annotations

import json
import math
import tempfile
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
from backend.sandbox.runner import run_handshake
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
TMP_LAST_RUN_PATH = Path(tempfile.gettempdir()) / "qmigrate_last_run.json"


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
    virtual_inventory: bool = False,
) -> list[HandshakeResult]:
    results: list[HandshakeResult] = []
    for ch in channels:
        mode = modes_by_channel.get(ch.id, "classical")
        client_g, server_g, cert_mode = _client_groups_for_channel(ch, mode)
        target_svc, _ = (ch.target, ch.client_capability)
        res = run_handshake(
            channel_id=ch.id,
            client_groups=client_g,
            server_target="svc_switch:8443" if virtual_inventory else f"{target_svc}:8443",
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
    total_risk = sum(risk_map.values())

    succeeded = sum(1 for h in handshakes if h.success)
    success_rate = round(succeeded / len(handshakes), 4) if handshakes else 0.0

    hybrid_risk = sum(
        risk_map.get(h.channel_id, 0.0)
        for h in handshakes
        if h.success and h.negotiated_group and "MLKEM" in h.negotiated_group.upper()
    )
    quantum_safe_fraction = round(hybrid_risk / total_risk, 4) if total_risk else 0.0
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
    inventory=None,
    strategy: str = 'balanced',
) -> dict[str, Any]:
    """Execute the full Q-MIGRATE pipeline across classical, naive, and optimized scenarios."""
    # 1. Load CBOM, build graph, score risk
    services, channels = inventory if inventory is not None else load_cbom()
    if inventory is not None:
        sandbox_mode = 'local'
        save_cache = False
    graph = build_graph(services, channels)
    risks = score_channels(channels, services, graph, z_years=z_years)

    graph_summary = {
        "custom_inventory": inventory is not None,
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
        channels, classical_modes, sandbox_mode=sandbox_mode, virtual_inventory=inventory is not None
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
        channels, naive_modes, sandbox_mode=sandbox_mode, virtual_inventory=inventory is not None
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

    # 5. Preflight recommended hybrid policies on isolated sandbox endpoints.
    recommended = {p.channel_id: p.mode for p in council_res.final_policies}
    preflight_modes = {c.id: recommended.get(c.id, "classical") if c.client_capability != "legacy_only" else "exception" for c in channels}
    preflight = _run_channel_handshakes(channels, preflight_modes, sandbox_mode=sandbox_mode, virtual_inventory=inventory is not None)
    classical_latency = {h.channel_id: h.latency_ms for h in hs_classical}
    blocked = {h.channel_id for h in preflight if not h.success or "MLKEM" not in (h.negotiated_group or "").upper()}
    latency_overhead = {h.channel_id: max(0.0, h.latency_ms - classical_latency[h.channel_id]) for h in preflight if h.success and h.latency_ms is not None and classical_latency.get(h.channel_id) is not None}
    # 5. Run CP-SAT optimizer and validate plan + council policies
    opt_plan = optimize(
        channels, risks, budget_per_phase=budget_per_phase, phases=phases, strategy=strategy, latency_overhead=latency_overhead, blocked_channels=blocked
    )
    plan_violations = validate_plan(opt_plan, channels)
    if plan_violations:
        raise ValueError("Invalid optimizer plan")
    # Council is advisory; the executable schedule owns migration eligibility.
    active_modes = {c.id: "exception" if c.client_capability == "legacy_only" else "classical" for c in channels}
    phase_handshakes = []
    committed = set()
    recovery_plan = None
    hs_optimized = hs_classical
    for step in opt_plan.steps:
        candidate = dict(active_modes)
        for cid in step.channel_ids:
            candidate[cid] = preflight_modes[cid]
        trial = _run_channel_handshakes(channels, candidate, sandbox_mode=sandbox_mode, virtual_inventory=inventory is not None)
        by_id = {h.channel_id: h for h in trial}
        passed = all(h.success for h in trial) and all(
            by_id[cid].negotiated_group and "MLKEM" in by_id[cid].negotiated_group.upper()
            for cid in committed.union(step.channel_ids)
        )
        if passed:
            active_modes = candidate
            committed.update(step.channel_ids)
            hs_optimized = trial
        else:
            # Roll back the entire candidate phase; stop dependent phases.
            hs_optimized = _run_channel_handshakes(channels, active_modes, sandbox_mode=sandbox_mode, virtual_inventory=inventory is not None)
        metrics = _build_scenario_result("optimized", hs_optimized, risks, None)
        phase_handshakes.append({
            "phase": step.phase,
            "attempted_channels": step.channel_ids,
            "migrated_channels": step.channel_ids if passed else [],
            "committed_channels": sorted(committed),
            "effort": step.effort,
            "handshakes": [h.model_dump() for h in trial],
            "all_succeeded": passed,
            "rolled_back": not passed,
            "residual_risk": metrics.residual_risk,
            "handshake_success_rate": metrics.handshake_success_rate,
            "quantum_safe_fraction": metrics.quantum_safe_fraction,
        })
        if not passed:
            # Propose a fresh schedule for remaining channels, excluding failed
            # candidates and their dependents. A new run requires operator review.
            blocked = blocked.union(step.channel_ids)
            remaining = [c.model_copy(update={"prerequisites": [d for d in c.prerequisites if d not in committed],
                                          "client_capability": "legacy_only" if c.id in blocked else c.client_capability})
                         for c in channels if c.id not in committed]
            recovery_plan = optimize(remaining, [r for r in risks if r.channel_id not in committed], budget_per_phase=budget_per_phase, phases=phases, strategy=strategy, latency_overhead=latency_overhead, blocked_channels=blocked).model_dump()
            break
    effective_policies = [
        Policy(channel_id=c.id, mode=active_modes[c.id],
               groups=("X25519MLKEM768" if active_modes[c.id] == "hybrid_only" else "X25519MLKEM768:X25519") if c.id in committed else "X25519",
               rationale=("Validated scheduled migration" if c.id in committed else
                          "Legacy compatibility exception; compensating controls pending review" if c.client_capability == "legacy_only" else
                          "Not committed under current schedule"))
        for c in channels
    ]
    policy_violations = validate_policies(effective_policies, channels, risks)
    diff = graph_diff(services, channels, effective_policies, risks=risks)
    tx_optimized = run_transactions(
        count=tx_count, tamper_rate=tamper_rate, seed=42, channel_handshakes=hs_optimized
    )
    scen_optimized = _build_scenario_result(
        "optimized", hs_optimized, risks, tx_optimized
    )

    output: dict[str, Any] = {
        "strategy": strategy,
        "preflight": [h.model_dump() for h in preflight],
        "inventory_source": "custom" if inventory is not None else "demo",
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
        "policies": [p.model_dump() for p in effective_policies],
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
        "recovery_plan": recovery_plan,
        "latency_stats": {
            "classical": _latency_summary(hs_classical),
            "naive_hybrid": _latency_summary(hs_naive),
            "optimized": _latency_summary(hs_optimized),
        },
    }

    if save_cache:
        serialized = json.dumps(output, indent=2)
        try:
            LAST_RUN_PATH.parent.mkdir(parents=True, exist_ok=True)
            LAST_RUN_PATH.write_text(serialized, encoding="utf-8")
        except OSError:
            TMP_LAST_RUN_PATH.write_text(serialized, encoding="utf-8")

    return output


if __name__ == "__main__":
    res = run_pipeline(tx_count=40, tamper_rate=0.05)
    print(json.dumps({"scenarios": res["scenarios"], "plan": res["plan"]}, indent=2))
