"""FastAPI application exposing Q-MIGRATE backend intelligence, sandbox, AI, and pipeline APIs."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.ai.council import run_council
from backend.engine.cbom import load_cbom
from backend.engine.diff import graph_diff
from backend.engine.graph import blast_radius_details, build_graph
from backend.engine.optimizer import naive_plan, optimize
from backend.engine.risk import score_channels
from backend.engine.rules import validate_policies
from backend.orchestrator import LAST_RUN_PATH, run_pipeline
from backend.sandbox.txgen import run_transactions
from backend.schemas import (
    MigrationPlan,
    Policy,
    RiskResult,
    RuleViolation,
    TxResult,
)

app = FastAPI(
    title="Q-MIGRATE API",
    description="Post-Quantum Cryptography migration intelligence, AI council, and OpenSSL sandbox API.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class OptimizeRequest(BaseModel):
    budget: int = Field(default=6, ge=1, le=50)
    phases: int = Field(default=4, ge=1, le=10)
    z: float = Field(default=10.0, ge=1.0, le=30.0)


class TxRunRequest(BaseModel):
    count: int = Field(default=200, ge=1, le=2000)
    tamper_rate: float = Field(default=0.05, ge=0.0, le=1.0)


class CouncilRunRequest(BaseModel):
    use_fallback: bool = False
    z: float = Field(default=10.0, ge=1.0, le=30.0)


class PipelineRunRequest(BaseModel):
    z_years: float = Field(default=10.0, ge=1.0, le=30.0)
    budget_per_phase: int = Field(default=6, ge=1, le=50)
    phases: int = Field(default=4, ge=1, le=10)
    tx_count: int = Field(default=200, ge=1, le=2000)
    tamper_rate: float = Field(default=0.05, ge=0.0, le=1.0)
    use_ai_fallback: bool = False


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/graph")
def get_graph(z: float = Query(default=10.0, ge=1.0, le=30.0)) -> dict:
    services, channels = load_cbom()
    graph = build_graph(services, channels)
    risks = score_channels(channels, services, graph, z_years=z)
    risk_by_id = {r.channel_id: r for r in risks}
    return {
        "nodes": [s.model_dump() for s in services],
        "edges": [
            {
                **c.model_dump(),
                "current_algorithm": f"{c.key_exchange} + {c.signature}",
                "risk": risk_by_id[c.id].model_dump(),
            }
            for c in channels
        ],
    }


@app.get("/api/risk", response_model=list[RiskResult])
def get_risk(z: float = Query(default=10.0, ge=1.0, le=30.0)) -> list[RiskResult]:
    services, channels = load_cbom()
    graph = build_graph(services, channels)
    return score_channels(channels, services, graph, z_years=z)


@app.get("/api/blast/{channel_id}")
def get_blast(channel_id: str) -> dict:
    services, channels = load_cbom()
    graph = build_graph(services, channels)
    try:
        affected, score = blast_radius_details(graph, channel_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "channel_id": channel_id,
        "affected_services": affected,
        "score": round(score, 4),
    }


@app.post("/api/validate", response_model=list[RuleViolation])
def post_validate(
    policies: list[Policy],
    z: float = Query(default=10.0, ge=1.0, le=30.0),
) -> list[RuleViolation]:
    services, channels = load_cbom()
    graph = build_graph(services, channels)
    risks = score_channels(channels, services, graph, z_years=z)
    return validate_policies(policies, channels, risks)


@app.post("/api/optimize", response_model=MigrationPlan)
def post_optimize(body: OptimizeRequest) -> MigrationPlan:
    services, channels = load_cbom()
    graph = build_graph(services, channels)
    risks = score_channels(channels, services, graph, z_years=body.z)
    return optimize(
        channels,
        risks,
        budget_per_phase=body.budget,
        phases=body.phases,
    )


@app.get("/api/optimize/baseline")
def get_optimize_baseline(
    budget: int = Query(default=6, ge=1, le=50),
    phases: int = Query(default=4, ge=1, le=10),
    z: float = Query(default=10.0, ge=1.0, le=30.0),
) -> dict:
    services, channels = load_cbom()
    graph = build_graph(services, channels)
    risks = score_channels(channels, services, graph, z_years=z)
    opt = optimize(channels, risks, budget_per_phase=budget, phases=phases)
    naive = naive_plan(channels)
    return {"optimized": opt.model_dump(), "naive": naive.model_dump()}


@app.post("/api/tx/run", response_model=TxResult)
def post_tx_run(body: TxRunRequest) -> TxResult:
    return run_transactions(count=body.count, tamper_rate=body.tamper_rate)


@app.post("/api/council/run")
def post_council_run(body: Optional[CouncilRunRequest] = None) -> dict:
    req = body or CouncilRunRequest()
    services, channels = load_cbom()
    graph = build_graph(services, channels)
    risks = score_channels(channels, services, graph, z_years=req.z)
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
    res = run_council(
        risks=risks,
        graph_summary=graph_summary,
        failing_handshakes=None,
        validator=lambda pols: validate_policies(pols, channels, risks),
        use_fallback=req.use_fallback,
    )
    return res.model_dump()


@app.post("/api/pipeline/run")
def post_pipeline_run(body: Optional[PipelineRunRequest] = None) -> dict:
    req = body or PipelineRunRequest()
    return run_pipeline(
        z_years=req.z_years,
        budget_per_phase=req.budget_per_phase,
        phases=req.phases,
        tx_count=req.tx_count,
        tamper_rate=req.tamper_rate,
        use_ai_fallback=req.use_ai_fallback,
    )


@app.get("/api/pipeline/last")
def get_pipeline_last() -> dict:
    if not LAST_RUN_PATH.exists():
        raise HTTPException(
            status_code=404,
            detail="No cached pipeline run found yet. POST /api/pipeline/run first.",
        )
    return json.loads(LAST_RUN_PATH.read_text(encoding="utf-8"))


@app.post("/api/diff")
def post_diff(policies: list[Policy], z: float = Query(default=10.0)) -> dict:
    services, channels = load_cbom()
    graph = build_graph(services, channels)
    risks = score_channels(channels, services, graph, z_years=z)
    return graph_diff(services, channels, policies, risks=risks)
