"""Mosca-based quantum risk scoring for Q-MIGRATE."""

from __future__ import annotations

import networkx as nx

from backend.engine.graph import blast_radius
from backend.schemas import Channel, RiskResult, Service


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def score_channels(
    channels: list[Channel],
    services: list[Service],
    graph: nx.DiGraph,
    z_years: float = 10.0,
) -> list[RiskResult]:
    """Score channels using Mosca's theorem (X + Y - Z), endpoint criticality, and blast radius."""
    service_crit = {s.id: s.criticality for s in services}
    results: list[RiskResult] = []

    for ch in channels:
        x = float(ch.data_shelf_life_years)
        y = float(ch.migration_effort)
        mosca_gap = round(x + y - float(z_years), 3)
        urgency = round(_clamp((mosca_gap + 5.0) / 20.0, 0.0, 1.0), 4)

        crit_u = service_crit.get(ch.source, graph.nodes[ch.source].get("criticality", 5))
        crit_v = service_crit.get(ch.target, graph.nodes[ch.target].get("criticality", 5))
        crit = ((crit_u + crit_v) / 2.0) / 10.0

        blast = round(blast_radius(graph, ch.id), 4)
        risk_score = round(100.0 * crit * (0.6 * urgency + 0.4 * blast), 2)

        if risk_score >= 60.0:
            band = "red"
        elif risk_score >= 30.0:
            band = "amber"
        else:
            band = "green"

        results.append(
            RiskResult(
                channel_id=ch.id,
                mosca_gap=mosca_gap,
                urgency=urgency,
                blast_radius=blast,
                risk_score=risk_score,
                band=band,
            )
        )

    results.sort(key=lambda r: (-r.risk_score, r.channel_id))
    return results
