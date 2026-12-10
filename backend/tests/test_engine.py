"""Unit tests for Aarav's backend intelligence engine (cbom, graph, risk, rules, optimizer, diff)."""

import json
from pathlib import Path

import pytest

from backend.engine.cbom import DEFAULT_CBOM_PATH, DEFAULT_TOPOLOGY_PATH, load_cbom
from backend.engine.diff import graph_diff
from backend.engine.graph import (
    blast_radius,
    blast_radius_details,
    build_graph,
    dependency_order,
    reachable_from,
)
from backend.engine.optimizer import naive_plan, optimize
from backend.engine.risk import score_channels
from backend.engine.rules import validate_plan, validate_policies, validate_policy
from backend.schemas import Channel, MigrationPlan, MigrationStep, Policy


def test_load_cbom_loads_10_services_and_10_channels() -> None:
    services, channels = load_cbom(DEFAULT_CBOM_PATH, DEFAULT_TOPOLOGY_PATH)
    assert len(services) == 10
    assert len(channels) == 10

    by_id = {c.id: c for c in channels}
    assert by_id["ch_03"].prerequisites == ["ch_04"]
    assert by_id["ch_04"].prerequisites == ["ch_08"]
    assert by_id["ch_10"].prerequisites == ["ch_03"]
    assert by_id["ch_07"].client_capability == "legacy_only"


def test_load_cbom_rejects_unknown_service_and_negative_values(tmp_path: Path) -> None:
    topo = json.loads(DEFAULT_TOPOLOGY_PATH.read_text(encoding="utf-8"))
    (tmp_path / "topology.json").write_text(json.dumps(topo), encoding="utf-8")

    bad_service = {
        "bomFormat": "CycloneDX-CBOM-lite",
        "version": 1,
        "components": [
            {
                "id": "ch_99",
                "source": "svc_missing",
                "target": "svc_core",
                "key_exchange": "RSA-2048",
                "signature": "RSA-2048",
                "data_shelf_life_years": 5,
                "migration_effort": 2,
                "client_capability": "hybrid_capable",
            }
        ],
    }
    bad_path = tmp_path / "cbom_bad_svc.json"
    bad_path.write_text(json.dumps(bad_service), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown source service"):
        load_cbom(bad_path, tmp_path / "topology.json")

    bad_neg = {
        "bomFormat": "CycloneDX-CBOM-lite",
        "version": 1,
        "components": [
            {
                "id": "ch_99",
                "source": "svc_switch",
                "target": "svc_core",
                "key_exchange": "RSA-2048",
                "signature": "RSA-2048",
                "data_shelf_life_years": -1,
                "migration_effort": 2,
                "client_capability": "hybrid_capable",
            }
        ],
    }
    bad_neg_path = tmp_path / "cbom_bad_neg.json"
    bad_neg_path.write_text(json.dumps(bad_neg), encoding="utf-8")
    with pytest.raises(ValueError, match="negative"):
        load_cbom(bad_neg_path, tmp_path / "topology.json")


def test_graph_blast_radius_and_dependency_order() -> None:
    services, channels = load_cbom()
    g = build_graph(services, channels)

    # Hand-computed: total criticality = 77.
    # ch_04 (switch -> core): affected = {core(10), switch(10), gateway(9), portal(6), mobile(8)} = 43
    nodes_04, score_04 = blast_radius_details(g, "ch_04")
    assert set(nodes_04) == {
        "svc_core",
        "svc_switch",
        "svc_gateway",
        "svc_portal",
        "svc_mobile",
    }
    assert score_04 == pytest.approx(43 / 77, rel=1e-6)
    assert blast_radius(g, "ch_04") == pytest.approx(43 / 77, rel=1e-6)

    # ch_07 (switch -> partner): affected = {partner(7), switch(10), gateway(9), portal(6), mobile(8)} = 40
    assert blast_radius(g, "ch_07") == pytest.approx(40 / 77, rel=1e-6)

    order = dependency_order(g)
    assert order.index("ch_08") < order.index("ch_04") < order.index("ch_03") < order.index("ch_10")

    assert "svc_hsm" in reachable_from(g, "svc_portal")
    assert "svc_partner" in reachable_from(g, "svc_gateway")


def test_graph_dependency_order_rejects_cycles() -> None:
    services, channels = load_cbom()
    cyclic_channels = [
        Channel(
            id="ch_a",
            source="svc_portal",
            target="svc_gateway",
            key_exchange="ECDHE-P256",
            signature="RSA-2048",
            data_shelf_life_years=2,
            migration_effort=1,
            client_capability="hybrid_capable",
            prerequisites=["ch_b"],
        ),
        Channel(
            id="ch_b",
            source="svc_gateway",
            target="svc_switch",
            key_exchange="ECDHE-P256",
            signature="RSA-2048",
            data_shelf_life_years=2,
            migration_effort=1,
            client_capability="hybrid_capable",
            prerequisites=["ch_a"],
        ),
    ]
    g = build_graph(services, cyclic_channels)
    with pytest.raises(ValueError, match="Cycle"):
        dependency_order(g)


def test_risk_ranking_changes_when_z_changes() -> None:
    services, channels = load_cbom()
    g = build_graph(services, channels)

    r_z10 = score_channels(channels, services, g, z_years=10.0)
    r_z18 = score_channels(channels, services, g, z_years=18.0)

    assert len(r_z10) == 10
    assert r_z10[0].channel_id == "ch_08"
    assert r_z10[0].band == "red"

    # With Z=18 (threat further out), Mosca gaps drop and ranking/scores shift
    by_10 = {r.channel_id: r for r in r_z10}
    by_18 = {r.channel_id: r for r in r_z18}
    assert by_18["ch_04"].risk_score < by_10["ch_04"].risk_score
    ranking_10 = [r.channel_id for r in r_z10]
    ranking_18 = [r.channel_id for r in r_z18]
    assert ranking_10 != ranking_18


def test_rules_r1_to_r5_and_plan_validation() -> None:
    services, channels = load_cbom()
    g = build_graph(services, channels)
    risks = score_channels(channels, services, g, z_years=10.0)
    risk_map = {r.channel_id: r for r in risks}
    ch_map = {c.id: c for c in channels}

    # R1: hybrid_only on legacy_only ch_07
    v_r1 = validate_policy(
        Policy(channel_id="ch_07", mode="hybrid_only", groups="X25519MLKEM768"),
        ch_map["ch_07"],
    )
    assert any(v.rule_id == "R1" for v in v_r1)

    # R2: classical on red-band ch_08
    v_r2 = validate_policy(
        Policy(channel_id="ch_08", mode="classical", groups="X25519"),
        ch_map["ch_08"],
        risk=risk_map["ch_08"],
    )
    assert any(v.rule_id == "R2" for v in v_r2)

    # R3: hybrid_preferred missing X25519
    v_r3 = validate_policy(
        Policy(channel_id="ch_03", mode="hybrid_preferred", groups="X25519MLKEM768"),
        ch_map["ch_03"],
    )
    assert any(v.rule_id == "R3" for v in v_r3)

    # R5: exception without compensating rationale
    v_r5 = validate_policy(
        Policy(channel_id="ch_07", mode="exception", groups="X25519", rationale="later"),
        ch_map["ch_07"],
    )
    assert any(v.rule_id == "R5" for v in v_r5)

    # R4: ch_03 scheduled before ch_04 in plan
    bad_plan = MigrationPlan(
        steps=[
            MigrationStep(phase=1, channel_ids=["ch_03"], effort=3),
            MigrationStep(phase=2, channel_ids=["ch_04", "ch_08"], effort=8),
        ],
        unmigrated=["ch_07"],
        objective_value=10.0,
        solver_status="TEST",
    )
    v_r4 = validate_plan(bad_plan, channels)
    assert any(v.rule_id == "R4" for v in v_r4)


def test_optimizer_produces_feasible_plan_and_naive_breaks_rules() -> None:
    services, channels = load_cbom()
    g = build_graph(services, channels)
    risks = score_channels(channels, services, g, z_years=10.0)

    plan = optimize(channels, risks, budget_per_phase=6, phases=4)
    assert plan.solver_status in ("OPTIMAL", "FEASIBLE")
    assert "ch_07" in plan.unmigrated
    assert all(step.effort <= 6 for step in plan.steps)
    assert validate_plan(plan, channels) == []

    phase_of = {
        cid: step.phase for step in plan.steps for cid in step.channel_ids
    }
    assert phase_of["ch_08"] < phase_of["ch_04"] < phase_of["ch_03"] < phase_of["ch_10"]

    naive = naive_plan(channels)
    naive_violations = validate_plan(naive, channels)
    assert any(v.channel_id == "ch_07" and v.rule_id == "R1" for v in naive_violations)


def test_graph_diff_colors_and_counts() -> None:
    services, channels = load_cbom()
    policies = [
        Policy(
            channel_id=c.id,
            mode="exception" if c.id == "ch_07" else "hybrid_preferred",
            groups="X25519" if c.id == "ch_07" else "X25519MLKEM768:X25519",
            rationale="IPsec tunnel compensating control" if c.id == "ch_07" else "PQC",
        )
        for c in channels
    ]
    diff = graph_diff(services, channels, policies)
    assert diff["summary"]["hybrid_channels"] == 9
    assert diff["summary"]["exception_channels"] == 1
    assert diff["summary"]["classical_channels"] == 0


def test_strategy_and_preflight_constraints():
    services, channels = load_cbom()
    risks = score_channels(channels, services, build_graph(services, channels))
    for strategy in ("security", "balanced", "cost", "continuity"):
        plan = optimize(channels, risks, strategy=strategy, blocked_channels={"ch_08"})
        assert not validate_plan(plan, channels)
        assert {"ch_08", "ch_04", "ch_03", "ch_10"}.issubset(plan.unmigrated)
        assert all(step.effort <= 6 for step in plan.steps)
