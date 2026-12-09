"""Before/after cryptographic migration diff for Q-MIGRATE."""

from __future__ import annotations

from typing import Optional

from backend.schemas import Channel, Policy, RiskResult, Service


def _edge_color(mode: str) -> str:
    if mode in ("hybrid_preferred", "hybrid_only"):
        return "green"
    if mode == "exception":
        return "amber"
    return "red"


def graph_diff(
    services: list[Service],
    channels: list[Channel],
    after_policies: list[Policy],
    risks: Optional[list[RiskResult]] = None,
) -> dict:
    """Compute before/after algorithm diff per edge and node for frontend rendering."""
    policy_map = {p.channel_id: p for p in after_policies}
    risk_map = {r.channel_id: r for r in risks} if risks else {}

    edge_diffs: list[dict] = []
    node_modes: dict[str, set[str]] = {s.id: set() for s in services}

    for ch in channels:
        pol = policy_map.get(ch.id)
        after_mode = pol.mode if pol else "classical"
        after_groups = pol.groups if pol else ch.key_exchange
        color = _edge_color(after_mode)

        node_modes.setdefault(ch.source, set()).add(after_mode)
        node_modes.setdefault(ch.target, set()).add(after_mode)

        risk = risk_map.get(ch.id)
        edge_diffs.append(
            {
                "channel_id": ch.id,
                "source": ch.source,
                "target": ch.target,
                "before_kex": ch.key_exchange,
                "before_sig": ch.signature,
                "after_mode": after_mode,
                "after_groups": after_groups,
                "changed": after_mode != "classical",
                "color": color,
                "risk_score": risk.risk_score if risk else None,
                "rationale": pol.rationale if pol else "",
            }
        )

    node_diffs: list[dict] = []
    for svc in services:
        modes = node_modes.get(svc.id, set())
        if not modes or modes == {"classical"}:
            status = "classical"
        elif "exception" in modes or "classical" in modes:
            status = "mixed"
        else:
            status = "hybrid"
        node_diffs.append(
            {
                "service_id": svc.id,
                "name": svc.name,
                "criticality": svc.criticality,
                "status": status,
                "modes": sorted(modes),
            }
        )

    summary = {
        "total_channels": len(channels),
        "hybrid_channels": sum(1 for e in edge_diffs if e["color"] == "green"),
        "exception_channels": sum(1 for e in edge_diffs if e["color"] == "amber"),
        "classical_channels": sum(1 for e in edge_diffs if e["color"] == "red"),
    }
    return {"summary": summary, "nodes": node_diffs, "edges": edge_diffs}
