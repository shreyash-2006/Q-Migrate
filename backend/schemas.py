"""Shared Pydantic v2 schemas for Q-MIGRATE."""

from typing import Literal, Optional
from pydantic import BaseModel, Field

Capability = Literal["hybrid_capable", "legacy_only"]


class Service(BaseModel):
    id: str
    name: str
    criticality: int = Field(ge=1, le=10)
    real_container: bool = False


class Channel(BaseModel):
    id: str
    source: str
    target: str
    key_exchange: str
    signature: str
    data_shelf_life_years: float
    migration_effort: int
    client_capability: Capability
    prerequisites: list[str] = Field(default_factory=list)


class RiskResult(BaseModel):
    channel_id: str
    mosca_gap: float  # X + Y - Z
    urgency: float  # 0..1
    blast_radius: float  # 0..1 normalized
    risk_score: float  # 0..100
    band: Literal["red", "amber", "green"]


class Policy(BaseModel):
    channel_id: str
    mode: Literal["classical", "hybrid_preferred", "hybrid_only", "exception"]
    groups: str  # e.g. "X25519MLKEM768:X25519"
    rationale: str = ""


class RuleViolation(BaseModel):
    channel_id: str
    rule_id: str
    message: str


class MigrationStep(BaseModel):
    phase: int  # 1..4
    channel_ids: list[str]
    effort: int


class MigrationPlan(BaseModel):
    steps: list[MigrationStep]
    unmigrated: list[str]
    objective_value: float
    solver_status: str
    strategy: str = 'baseline'


class HandshakeResult(BaseModel):
    channel_id: str
    client_groups: str
    server_groups: str
    success: bool
    negotiated_group: Optional[str] = None
    latency_ms: Optional[float] = None
    error: Optional[str] = None


class TxResult(BaseModel):
    total: int
    committed: int
    rejected_bad_signature: int
    failed_connection: int
    ledger_balanced: bool
    avg_latency_ms: float


class ScenarioResult(BaseModel):
    name: Literal["classical", "naive_hybrid", "optimized"]
    handshake_success_rate: float
    quantum_safe_fraction: float  # share of risk-weighted traffic on hybrid
    residual_risk: float
    downtime_events: int
    tx: Optional[TxResult] = None
