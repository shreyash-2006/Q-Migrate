"""Tests for FastAPI routes and central orchestration pipeline."""

from fastapi.testclient import TestClient

from backend.main import app
from backend.orchestrator import LAST_RUN_PATH, run_pipeline

client = TestClient(app)


def test_core_engine_routes() -> None:
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_graph = client.get("/api/graph?z=10")
    assert r_graph.status_code == 200
    data_graph = r_graph.json()
    assert len(data_graph["nodes"]) == 10
    assert len(data_graph["edges"]) == 10

    r_risk_10 = client.get("/api/risk?z=10")
    r_risk_18 = client.get("/api/risk?z=18")
    assert r_risk_10.status_code == 200
    assert r_risk_18.status_code == 200
    assert [r["channel_id"] for r in r_risk_10.json()] != [
        r["channel_id"] for r in r_risk_18.json()
    ]

    r_blast = client.get("/api/blast/ch_04")
    assert r_blast.status_code == 200
    blast = r_blast.json()
    assert blast["channel_id"] == "ch_04"
    assert "svc_core" in blast["affected_services"]
    assert 0.5 < blast["score"] < 0.6

    r_opt = client.post("/api/optimize", json={"budget": 6, "phases": 4, "z": 10.0})
    assert r_opt.status_code == 200
    plan = r_opt.json()
    assert "ch_07" in plan["unmigrated"]
    assert len(plan["steps"]) >= 1

    r_val = client.post(
        "/api/validate",
        json=[
            {
                "channel_id": "ch_07",
                "mode": "hybrid_only",
                "groups": "X25519MLKEM768",
                "rationale": "",
            }
        ],
    )
    assert r_val.status_code == 200
    assert any(v["rule_id"] == "R1" for v in r_val.json())


def test_council_and_tx_routes() -> None:
    r_council = client.post("/api/council/run", json={"use_fallback": True, "z": 10.0})
    assert r_council.status_code == 200
    c = r_council.json()
    assert len(c["final_policies"]) == 10
    assert "ch_07" in c["accepted_risks"]

    r_tx = client.post("/api/tx/run", json={"count": 20, "tamper_rate": 0.1})
    assert r_tx.status_code == 200
    tx = r_tx.json()
    assert tx["total"] == 20
    assert tx["rejected_bad_signature"] == 2
    assert tx["committed"] == 18
    assert tx["ledger_balanced"] is True


def test_full_pipeline_end_to_end() -> None:
    res = run_pipeline(
        z_years=10.0,
        budget_per_phase=6,
        phases=4,
        tx_count=24,
        tamper_rate=0.08,
        use_ai_fallback=True,
        sandbox_mode="local",
        save_cache=True,
    )
    assert LAST_RUN_PATH.exists()
    scenarios = {s["name"]: s for s in res["scenarios"]}
    assert scenarios["classical"]["handshake_success_rate"] == 1.0
    assert scenarios["classical"]["quantum_safe_fraction"] == 0.0

    assert scenarios["naive_hybrid"]["downtime_events"] >= 1
    assert scenarios["naive_hybrid"]["handshake_success_rate"] < 1.0
    assert scenarios["naive_hybrid"]["tx"]["failed_connection"] > 0

    assert scenarios["optimized"]["handshake_success_rate"] == 1.0
    assert scenarios["optimized"]["downtime_events"] == 0
    assert scenarios["optimized"]["quantum_safe_fraction"] > 0.8
    assert scenarios["optimized"]["tx"]["ledger_balanced"] is True

    r_last = client.get("/api/pipeline/last")
    assert r_last.status_code == 200
    assert len(r_last.json()["scenarios"]) == 3

def test_schedule_controls_execution(monkeypatch):
    from backend import orchestrator as o
    from backend.schemas import HandshakeResult, TxResult

    def handshake(**kwargs):
        group = kwargs["client_groups"].split(":")[0]
        success = group in kwargs["server_groups"].split(":")
        return HandshakeResult(channel_id=kwargs["channel_id"], client_groups=kwargs["client_groups"], server_groups=kwargs["server_groups"], success=success, negotiated_group=group if success else None)

    monkeypatch.setattr(o, "run_handshake", handshake)
    monkeypatch.setattr(o, "run_transactions", lambda **kw: TxResult(total=0, committed=0, rejected_bad_signature=0, failed_connection=0, ledger_balanced=True, avg_latency_ms=0))
    res = o.run_pipeline(use_ai_fallback=True, save_cache=False)
    scheduled = {cid for step in res["plan"]["steps"] for cid in step["channel_ids"]}
    hybrid = {h["channel_id"] for h in res["handshakes"]["optimized"] if "MLKEM" in (h["negotiated_group"] or "")}
    assert hybrid == scheduled
    assert not hybrid.intersection(res["plan"]["unmigrated"])
    curve = [res["scenarios"][0]["residual_risk"]] + [p["residual_risk"] for p in res["phase_rollout"]]
    assert curve == sorted(curve, reverse=True)
    preflight_seen = set()
    def fail_candidate(**kwargs):
        result = handshake(**kwargs)
        if kwargs["server_groups"] == "X25519MLKEM768:X25519" and kwargs["channel_id"] in preflight_seen:
            result.success = False
            result.negotiated_group = None
        if kwargs["server_groups"] == "X25519MLKEM768:X25519":
            preflight_seen.add(kwargs["channel_id"])
        return result
    monkeypatch.setattr(o, "run_handshake", fail_candidate)
    failed = o.run_pipeline(use_ai_fallback=True, save_cache=False)
    assert len(failed["phase_rollout"]) == 1
    assert failed["phase_rollout"][0]["rolled_back"]
    assert not failed["phase_rollout"][0]["committed_channels"]
    assert failed["scenarios"][2]["residual_risk"] == failed["scenarios"][0]["residual_risk"]


def test_custom_inventory_preview():
    import json
    from backend.engine.cbom import DEFAULT_CBOM_PATH, DEFAULT_TOPOLOGY_PATH
    body = {"cbom": json.loads(DEFAULT_CBOM_PATH.read_text()), "topology": json.loads(DEFAULT_TOPOLOGY_PATH.read_text())}
    response = client.post("/api/inventory/preview", json=body)
    assert response.status_code == 200
    assert len(response.json()["risks"]) == 10
    body["cbom"]["components"][0]["source"] = "unknown-service"
    assert client.post("/api/inventory/preview", json=body).status_code == 422


def test_custom_pipeline_uses_uploaded_ids(monkeypatch):
    import json
    from backend import orchestrator as o
    from backend.engine.cbom import DEFAULT_CBOM_PATH, DEFAULT_TOPOLOGY_PATH
    from backend.schemas import HandshakeResult, TxResult
    cbom = json.loads(DEFAULT_CBOM_PATH.read_text())
    topo = json.loads(DEFAULT_TOPOLOGY_PATH.read_text())
    comp = cbom["components"][0]
    comp.update(id="custom_tls", prerequisites=[], client_capability="hybrid_capable")
    cbom["components"] = [comp]
    def handshake(**kw):
        assert kw["channel_id"] == "custom_tls"
        assert kw["mode"] == "local"
        group = kw["client_groups"].split(":")[0]
        return HandshakeResult(channel_id=kw["channel_id"], client_groups=kw["client_groups"], server_groups=kw["server_groups"], success=True, negotiated_group=group)
    def tx(**kw):
        assert {h.channel_id for h in kw["channel_handshakes"]} == {"custom_tls"}
        return TxResult(total=0, committed=0, rejected_bad_signature=0, failed_connection=0, ledger_balanced=True, avg_latency_ms=0)
    monkeypatch.setattr(o, "run_handshake", handshake)
    monkeypatch.setattr(o, "run_transactions", tx)
    response = client.post("/api/pipeline/run", json={"cbom": cbom, "topology": topo, "use_ai_fallback": True})
    assert response.status_code == 200
    result = response.json()
    assert result["inventory_source"] == "custom"
    assert {r["channel_id"] for r in result["risks"]} == {"custom_tls"}
    assert {p["channel_id"] for p in result["council"]["final_policies"]} == {"custom_tls"}
    assert {h["channel_id"] for h in result["handshakes"]["optimized"]} == {"custom_tls"}
