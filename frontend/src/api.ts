export type Capability = "hybrid_capable" | "legacy_only";
export type RiskBand = "red" | "amber" | "green";
export type PolicyMode =
  | "classical"
  | "hybrid_preferred"
  | "hybrid_only"
  | "exception";

export interface ServiceNode {
  id: string;
  name: string;
  criticality: number;
  real_container: boolean;
}

export interface RiskResult {
  channel_id: string;
  mosca_gap: number;
  urgency: number;
  blast_radius: number;
  risk_score: number;
  band: RiskBand;
}

export interface ChannelEdge {
  id: string;
  source: string;
  target: string;
  key_exchange: string;
  signature: string;
  data_shelf_life_years: number;
  migration_effort: number;
  client_capability: Capability;
  prerequisites: string[];
  current_algorithm?: string;
  risk?: RiskResult;
}

export interface GraphResponse {
  nodes: ServiceNode[];
  edges: ChannelEdge[];
}

export interface BlastResponse {
  channel_id: string;
  affected_services: string[];
  score: number;
}

export interface Policy {
  channel_id: string;
  mode: PolicyMode;
  groups: string;
  rationale: string;
}

export interface RuleViolation {
  channel_id: string;
  rule_id: string;
  message: string;
}

export interface MigrationStep {
  phase: number;
  channel_ids: string[];
  effort: number;
}

export type MigrationStrategy = 'security' | 'balanced' | 'cost' | 'continuity';
export interface MigrationPlan {
  strategy?: MigrationStrategy | 'baseline';
  steps: MigrationStep[];
  unmigrated: string[];
  objective_value: number;
  solver_status: string;
}

export interface HandshakeResult {
  channel_id: string;
  client_groups: string;
  server_groups: string;
  success: boolean;
  negotiated_group: string | null;
  latency_ms: number | null;
  error: string | null;
}

export interface TxResult {
  total: number;
  committed: number;
  rejected_bad_signature: number;
  failed_connection: number;
  ledger_balanced: boolean;
  avg_latency_ms: number;
}

export interface ScenarioResult {
  name: "classical" | "naive_hybrid" | "optimized";
  handshake_success_rate: number;
  quantum_safe_fraction: number;
  residual_risk: number;
  downtime_events: number;
  tx: TxResult | null;
}

export interface CouncilResponse {
  proposal: {
    reasoning: string;
    policies: Policy[];
  };
  review: {
    summary: string;
    objections: Array<{
      channel_id: string;
      severity: "blocker" | "warning" | "info";
      issue: string;
    }>;
    suggested_changes: Array<{
      channel_id: string;
      recommended_mode: PolicyMode;
      recommended_groups: string;
      reason: string;
    }>;
  };
  final_policies: Policy[];
  violations: RuleViolation[];
  used_fallback: boolean;
  adjudication_rationale: string;
  accepted_risks: string[];
}

export interface PhaseResult {
  phase: number;
  attempted_channels: string[];
  migrated_channels: string[];
  committed_channels: string[];
  effort: number;
  all_succeeded: boolean;
  rolled_back: boolean;
  residual_risk: number;
  handshake_success_rate: number;
  quantum_safe_fraction: number;
  handshakes: HandshakeResult[];
}
export interface InventoryInput { cbom: unknown; topology: unknown }
export interface InventoryPreview extends GraphResponse {
  blast: Record<string, BlastResponse>;
  naive: MigrationPlan;
  risks: RiskResult[];
  plan: MigrationPlan;
}
export interface PipelineResponse {
  strategy?: MigrationStrategy;
  preflight?: HandshakeResult[];
  inventory_source?: 'demo' | 'custom';
  phase_rollout?: PhaseResult[];
  recovery_plan?: MigrationPlan | null;
  executed_at_utc: string;
  z_years: number;
  budget_per_phase: number;
  phases: number;
  scenarios: ScenarioResult[];
  risks: RiskResult[];
  naive_plan: MigrationPlan;
  plan: MigrationPlan;
  policies: Policy[];
  rule_violations: RuleViolation[];
  plan_violations: RuleViolation[];
  council: CouncilResponse;
  diff: {
    summary: {
      total_channels: number;
      hybrid_channels: number;
      exception_channels: number;
      classical_channels: number;
    };
    edges: Array<{
      channel_id: string;
      source: string;
      target: string;
      before_kex: string;
      after_mode: string;
      after_groups: string;
      color: RiskBand;
      changed: boolean;
    }>;
  };
  handshakes: {
    classical: HandshakeResult[];
    naive_hybrid: HandshakeResult[];
    optimized: HandshakeResult[];
  };
  latency_stats: Record<
    string,
    { p50_ms: number; p95_ms: number; mean_ms: number }
  >;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(text || `HTTP ${resp.status}`);
  }
  return (await resp.json()) as T;
}

export const api = {
  previewInventory: (cbom: unknown, topology: unknown, z: number, budget: number, strategy: MigrationStrategy = 'balanced') =>
    request<InventoryPreview>("/api/inventory/preview", {
      method: "POST", body: JSON.stringify({ cbom, topology, z, budget, strategy, phases: 4 }),
    }),
  getGraph: (z = 10) => request<GraphResponse>(`/api/graph?z=${z}`),
  getRisk: (z = 10) => request<RiskResult[]>(`/api/risk?z=${z}`),
  getBlast: (channelId: string) =>
    request<BlastResponse>(`/api/blast/${encodeURIComponent(channelId)}`),
  validatePolicies: (policies: Policy[], z = 10) =>
    request<RuleViolation[]>(`/api/validate?z=${z}`, {
      method: "POST",
      body: JSON.stringify(policies),
    }),
  optimize: (budget = 6, phases = 4, z = 10) =>
    request<MigrationPlan>("/api/optimize", {
      method: "POST",
      body: JSON.stringify({ budget, phases, z }),
    }),
  getOptimizeBaseline: (budget = 6, phases = 4, z = 10, strategy: MigrationStrategy = 'balanced') =>
    request<{ optimized: MigrationPlan; naive: MigrationPlan }>(
      `/api/optimize/baseline?budget=${budget}&phases=${phases}&z=${z}&strategy=${strategy}`
    ),
  runCouncil: (useFallback = false, z = 10) =>
    request<CouncilResponse>("/api/council/run", {
      method: "POST",
      body: JSON.stringify({ use_fallback: useFallback, z }),
    }),
  runTx: (count = 200, tamperRate = 0.05) =>
    request<TxResult>("/api/tx/run", {
      method: "POST",
      body: JSON.stringify({ count, tamper_rate: tamperRate }),
    }),
  runPipeline: (params?: {
    strategy?: MigrationStrategy;
    cbom?: unknown;
    topology?: unknown;
    z_years?: number;
    budget_per_phase?: number;
    phases?: number;
    tx_count?: number;
    tamper_rate?: number;
    use_ai_fallback?: boolean;
  }) =>
    request<PipelineResponse>("/api/pipeline/run", {
      method: "POST",
      body: JSON.stringify(params ?? {}),
    }),
  getLastPipeline: () => request<PipelineResponse>("/api/pipeline/last"),
};
