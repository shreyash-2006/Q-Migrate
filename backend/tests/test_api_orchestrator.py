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
