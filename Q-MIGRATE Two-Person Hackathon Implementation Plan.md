# Q-MIGRATE: Two-Person Hackathon Implementation Plan

**Team:** Aarav (Backend Intelligence) and Shreyash (Sandbox, AI, Orchestration) **Deadline:** December 10, 2026, 9 PM IST target (EOD hard limit) **Working window:** Dec 8 (today), Dec 9, Dec 10 **Purpose of this doc:** A complete spec so that either teammate, or any LLM coding assistant, can build the project from it without asking questions.

---

## 1. Project in one paragraph

Q-MIGRATE helps a bank move from quantum-vulnerable cryptography (RSA-2048, ECDHE P-256) to post-quantum cryptography (hybrid X25519+ML-KEM-768 key exchange, ML-DSA signatures). It ingests a synthetic Cryptographic Bill of Materials (CBOM), scores quantum risk per communication channel, builds a service dependency graph to compute blast radius, uses an AI council to propose migration policies, uses deterministic rules plus an OR-Tools optimizer to produce a feasible migration order, and validates the result in a Docker sandbox with real TLS handshakes and synthetic banking transactions. The final output compares a **naive migration** against the **optimized migration** using measured and computed numbers.

**Pitch line:** *Q-MIGRATE finds a bank's quantum-vulnerable channels, predicts what breaks during migration, computes the safest order to fix them, then proves it with real PQC handshakes and transactions.*

## 2. Ground rules (read first)

1. **Software only.** No hardware. Everything runs in Docker on a laptop.
2. **Never implement cryptography yourself.** Use OpenSSL 3.5+ (native ML-KEM and ML-DSA) or liboqs.
3. **The LLM is advisory.** The deterministic rules engine and the optimizer make final decisions. LLM output is always validated against the rules engine.
4. **Every LLM call needs a canned fallback** (a saved JSON response) so the demo works with no internet or API failure.
5. **Integrate early.** Both developers must be able to run the other's component by end of Dec 9. Integration is the biggest risk, not missing features.
6. **Scope is fixed:** 8 to 10 services in the graph, 4 real containers, 3 AI agents, 4 frontend views, 3 benchmark scenarios. Do not add more until the full pipeline works.
7. **Be honest in claims.** Say "resistant to known quantum attacks", never "unbreakable". State hardware used for benchmarks.

## 3. Roles and ownership

| Subsystem | Owner | Priority |
| --- | --- | --- |
| Repo, schemas, topology (joint, first 60 min) | Both | P0 |
| CBOM ingestion | Aarav | P0 |
| Quantum risk scoring | Aarav | P0 |
| Knowledge graph + blast radius | Aarav | P0 |
| Compatibility rules engine | Aarav | P0 |
| CP-SAT migration optimizer | Aarav | P0 |
| Graph migration diff | Aarav | P1 |
| PQC TLS sandbox (Docker + OpenSSL) | Shreyash | P0 |
| AI council (3 agents) | Shreyash | P0 |
| Synthetic banking transaction API + ledger | Shreyash | P0 |
| Central orchestration pipeline | Shreyash | P0 |
| Policy diff/review UI | Shreyash | P1 |
| Frontend views 1 and 2 (Graph, Risk) | Aarav | P0 |
| Frontend views 3 and 4 (Council, Sandbox/Results) | Shreyash | P0 |
| README, architecture, demo recording | Both | P0 |

**Interface rule:** Aarav exposes pure Python functions in `backend/engine/`. Shreyash's orchestrator imports and calls them. Nobody edits the other's folder without a message.

## 4. Tech stack

- **Language:** Python 3.12 (backend), TypeScript (frontend)
- **API:** FastAPI + Uvicorn, Pydantic v2 schemas
- **Graph:** NetworkX
- **Optimizer:** Google OR-Tools (CP-SAT)
- **Crypto sandbox:** Docker Compose, OpenSSL 3.5+ (check with `openssl version` and `openssl list -kem-algorithms`). Fallback: OQS provider.
- **Transaction signing:** OpenSSL CLI `ML-DSA-65` keys via subprocess (fallback: liboqs-python)
- **Ledger:** SQLite with transactions
- **LLM:** Anthropic API via env var `ANTHROPIC_API_KEY`, model name in env var `LLM_MODEL` (do not hardcode). Fallback: JSON files in `backend/ai/fallbacks/`.
- **Frontend:** React + Vite, Cytoscape.js (graph), Recharts (charts), Tailwind
- **Testing:** pytest for backend

## 5. Repository structure

```
q-migrate/
  README.md
  docker-compose.yml
  .env.example
  data/
    cbom.json                # synthetic CBOM (Section 7)
    topology.json            # services and edges (Section 6)
  backend/
    main.py                  # FastAPI app, routes
    schemas.py               # ALL shared Pydantic models (Section 8)
    engine/                  # Aarav
      cbom.py                # parse + validate CBOM
      risk.py                # Mosca-based scoring
      graph.py               # NetworkX graph, blast radius
      rules.py               # compatibility rules
      optimizer.py           # CP-SAT model
      diff.py                # graph diff before/after
    sandbox/                 # Shreyash
      runner.py              # docker exec handshake tests
      ledger.py              # SQLite atomic transfers
      signing.py             # ML-DSA sign/verify
      txgen.py               # synthetic transaction generator
    ai/                      # Shreyash
      council.py             # proposer, reviewer, adjudicator
      prompts.py
      fallbacks/*.json
    orchestrator.py          # Shreyash: runs full pipeline
    tests/
  sandbox/
    certs/                   # generated certs (script)
    gen_certs.sh
    Dockerfile.openssl       # image with OpenSSL 3.5+
  frontend/
    src/views/{Graph,Risk,Council,Results}.tsx
    src/api.ts
  scripts/
    run_benchmarks.py
```

## 6. Synthetic bank topology

Ten services (IDs are fixed; use exactly these). `criticality` is 1 to 10.

| ID | Name | Criticality | Real container? |
| --- | --- | --- | --- |
| svc\_gateway | API Gateway | 9 | Yes |
| svc\_portal | Customer Portal | 6 | No |
| svc\_mobile | Mobile Backend (UPI-style) | 8 | No |
| svc\_switch | Payment Switch | 10 | Yes |
| svc\_core | Core Banking / Ledger | 10 | Yes |
| svc\_card | Card Processor | 8 | No |
| svc\_fraud | Fraud Engine | 7 | No |
| svc\_notify | Notification Service | 3 | No |
| svc\_hsm | HSM Gateway | 9 | No |
| svc\_partner | Partner Bank Link (legacy) | 7 | Yes (legacy-only) |

Channels (directed edges, caller to callee). Each edge has a `channel_id`, current algorithms, `data_shelf_life_years` (X), `migration_effort` (Y in years for Mosca and effort points for optimizer), and `client_capability` (`hybrid_capable` or `legacy_only`).

```
ch_01 portal -> gateway        ECDHE-P256 + RSA-2048   X=2    effort=2 hybrid_capable
ch_02 mobile -> gateway        ECDHE-P256 + RSA-2048   X=3    effort=2 hybrid_capable
ch_03 gateway -> switch        ECDHE-P256 + RSA-2048   X=10   effort=3 hybrid_capable
ch_04 switch -> core           RSA-2048                X=15   effort=4 hybrid_capable
ch_05 switch -> card           RSA-2048                X=7    effort=3 hybrid_capable
ch_06 switch -> fraud          ECDHE-P256              X=5    effort=2 hybrid_capable
ch_07 switch -> partner        RSA-2048                X=10   effort=5 legacy_only   <- the blocker
ch_08 core -> hsm              RSA-2048                X=20   effort=4 hybrid_capable
ch_09 fraud -> notify          ECDHE-P256              X=1    effort=1 hybrid_capable
ch_10 mobile -> switch         ECDHE-P256 + RSA-2048   X=5    effort=3 hybrid_capable
```

Dependency semantics: if service B depends on A, B's blast radius includes A's failure. For the graph, an edge `u -> v` means u calls v; **blast radius of migrating channel (u,v)** = weighted set of services that can no longer communicate if that channel breaks = all services that can reach `u` (callers) plus `v` itself, weighted by criticality.

**Prerequisites (for the optimizer):** a channel cannot be migrated until the downstream channel it depends on is migrated or marked compatible. Initial prerequisites: ch\_03 requires ch\_04; ch\_10 requires ch\_03; ch\_04 requires ch\_08; ch\_07 requires a policy exception (see rules).

## 7. Synthetic CBOM format

File `data/cbom.json`, CycloneDX-inspired but simplified:

```json
{
  "bomFormat": "CycloneDX-CBOM-lite",
  "version": 1,
  "components": [
    {
      "id": "ch_03",
      "type": "tls-channel",
      "source": "svc_gateway",
      "target": "svc_switch",
      "key_exchange": "ECDHE-P256",
      "signature": "RSA-2048",
      "tls_version": "1.3",
      "data_shelf_life_years": 10,
      "migration_effort": 3,
      "client_capability": "hybrid_capable"
    }
  ]
}
```

Generate all 10 components from the table in Section 6. The parser must reject unknown service IDs and negative values with a clear error.

## 8. Shared schemas (`backend/schemas.py`)

Freeze these in the first hour. Both developers code against them.

```python
from pydantic import BaseModel, Field
from typing import Literal, Optional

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
    prerequisites: list[str] = []

class RiskResult(BaseModel):
    channel_id: str
    mosca_gap: float          # X + Y - Z
    urgency: float            # 0..1
    blast_radius: float       # 0..1 normalized
    risk_score: float         # 0..100
    band: Literal["red", "amber", "green"]

class Policy(BaseModel):
    channel_id: str
    mode: Literal["classical", "hybrid_preferred", "hybrid_only", "exception"]
    groups: str               # e.g. "X25519MLKEM768:X25519"
    rationale: str = ""

class RuleViolation(BaseModel):
    channel_id: str
    rule_id: str
    message: str

class MigrationStep(BaseModel):
    phase: int                # 1..4
    channel_ids: list[str]
    effort: int

class MigrationPlan(BaseModel):
    steps: list[MigrationStep]
    unmigrated: list[str]
    objective_value: float
    solver_status: str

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
    quantum_safe_fraction: float      # share of risk-weighted traffic on hybrid
    residual_risk: float
    downtime_events: int
    tx: Optional[TxResult] = None
```

## 9. Aarav's components (backend intelligence)

### 9.1 `engine/cbom.py`

`load_cbom(path) -> tuple[list[Service], list[Channel]]`. Reads `cbom.json` and `topology.json`, validates with Pydantic, applies the prerequisites from Section 6.

### 9.2 `engine/risk.py`

`score_channels(channels, services, graph, z_years: float = 10.0) -> list[RiskResult]`

Formula (deterministic, document it in the README):

```
mosca_gap = X + Y - Z                      # X shelf life, Y = migration_effort (years proxy), Z = years to quantum threat
urgency   = clamp((mosca_gap + 5) / 20, 0, 1)
crit      = average criticality of the two endpoint services / 10
blast     = normalized blast radius from graph.py (0..1)
risk      = 100 * crit * (0.6*urgency + 0.4*blast)
band      = red if risk >= 60, amber if >= 30, else green
```

`z_years` is an adjustable input (frontend slider, range 5 to 20). A test must show the ranking changes when Z changes.

### 9.3 `engine/graph.py`

- `build_graph(services, channels) -> nx.DiGraph` with node attribute `criticality` and edge attribute `channel_id`.
- `blast_radius(graph, channel_id) -> float`: take edge (u,v); affected = `{v} | nx.ancestors(graph, u) | {u}`; return sum of criticality of affected divided by sum of criticality of all nodes.
- `dependency_order(graph) -> list[str]`: topological order over channel prerequisites (use a prerequisite DAG; raise on cycles).
- `reachable_from(graph, service_id) -> set[str]`.

Unit tests: a hand-computed blast radius for ch\_04 and ch\_07.

### 9.4 `engine/rules.py` (deterministic compatibility rules)

`validate_policy(policy, channel) -> list[RuleViolation]`. Rules:

| Rule ID | Rule |
| --- | --- |
| R1 | `hybrid_only` on a `legacy_only` channel is a violation (handshake will fail). |
| R2 | `classical` on a channel with risk band red is a warning-level violation. |
| R3 | `hybrid_preferred` requires groups string containing both `X25519MLKEM768` and `X25519`. |
| R4 | A channel cannot be moved to hybrid before its prerequisites are migrated or excepted. |
| R5 | `exception` requires a non-empty rationale and keeps the channel in an "accepted risk" list with a compensating control noted (e.g. IPsec tunnel or short key rotation). |

`validate_plan(plan, channels) -> list[RuleViolation]` checks R4 across phases.

### 9.5 `engine/optimizer.py` (OR-Tools CP-SAT)

`optimize(channels, risks, budget_per_phase=6, phases=4) -> MigrationPlan`

Model:

- Boolean `x[c,p]` = channel c migrated in phase p (p in 1..4), plus `unmigrated[c]`. Each channel: `sum_p x[c,p] + unmigrated[c] == 1`.
- Legacy-only channels may be migrated only if they have an `exception` or gateway-translation option; simplest: force `unmigrated[ch_07] = 1` and add it to the accepted-risk list.
- Phase budget: `sum_c effort[c] * x[c,p] <= budget_per_phase` for each p.
- Prerequisites: for each prerequisite pair (c requires d): `phase(c) >= phase(d)` where `phase(c) = sum_p p * x[c,p]`, and `d` must be migrated if `c` is.
- Objective: minimize `sum_c risk_scaled[c] * (phase(c) if migrated else 5)` using integer-scaled risk (risk \* 10). This migrates high-risk channels earlier and penalizes leaving risk unmigrated.
- Set `max_time_in_seconds = 10`. Return solver status string.

**Naive baseline** `naive_plan(channels)`: migrate all channels in ID order, ignoring budget, prerequisites and compatibility. This is what produces failures in the sandbox.

### 9.6 `engine/diff.py` (P1)

`graph_diff(before, after)`: per node and edge, changed algorithm. Frontend colors edges red (classical), amber (exception), green (hybrid).

### 9.7 Aarav's API routes (in `backend/main.py`, thin wrappers)

| Method | Route | Returns |
| --- | --- | --- |
| GET | `/api/graph` | nodes, edges with current algorithm |
| GET | `/api/risk?z=10` | `list[RiskResult]` |
| GET | `/api/blast/{channel_id}` | affected services, score |
| POST | `/api/validate` | body `list[Policy]`, returns `list[RuleViolation]` |
| POST | `/api/optimize` | body `{budget, phases, z}`, returns `MigrationPlan` |

## 10. Shreyash's components (sandbox, AI, orchestration)

### 10.1 PQC TLS sandbox

**Image:** `sandbox/Dockerfile.openssl` must provide OpenSSL 3.5 or newer. Verify first with:

```
openssl version
openssl list -kem-algorithms | grep -i mlkem
openssl list -signature-algorithms | grep -i ml-dsa
```

If the base distro lacks 3.5, build OpenSSL 3.5.x from source in the Dockerfile, or use the OQS provider image. **Gate:** this must work by Dec 8, 2 PM. If not, switch to the fallback immediately.

**Certs:** `sandbox/gen_certs.sh` makes a CA and per-service certs. Use RSA-2048 for classical and ML-DSA-65 for PQ certs:

```
openssl genpkey -algorithm ML-DSA-65 -out svc.key
openssl req -new -x509 -key svc.key -subj "/CN=svc_switch" -days 30 -out svc.crt
```

**Containers (docker-compose):** `gateway`, `switch`, `core`, `partner`. Each runs `openssl s_server -accept <port> -cert -key -groups <GROUPS> -www`, where `GROUPS` is set by an environment variable so policies can be applied by restarting the container with new env.

**Handshake tests (`sandbox/runner.py`):** `run_handshake(channel_id, client_groups, server_target) -> HandshakeResult` runs `docker exec client openssl s_client -connect host:port -groups <client_groups> </dev/null`, measures wall time, and parses output for `Negotiated TLS1.3 group:` (fallback: `Server Temp Key`). A non-zero exit or `handshake failure` string means `success=False`.

Three required experiments (save outputs as JSON in `data/results/`):

1. **Classical:** server groups `X25519`, client `X25519`. Succeeds.
2. **Hybrid works:** server `X25519MLKEM768:X25519`, client `X25519MLKEM768`. Negotiates the hybrid group.
3. **Naive failure:** server `hybrid_only` (`X25519MLKEM768`), client is `legacy_only` with `-groups X25519`. Fails with no shared group. Explain honestly that this is what happens when a hybrid-only policy hits a legacy peer. The `partner` container plays the legacy peer.

Then the **optimized policy**: `hybrid_preferred` (`X25519MLKEM768:X25519`) for capable channels, and `exception` for ch\_07 so the partner link keeps `X25519` with a recorded compensating control.

### 10.2 Banking transaction simulation

- `sandbox/ledger.py`: SQLite tables `accounts(id, balance)` and `transactions(id, from, to, amount, status, signature)`. `transfer()` runs inside one DB transaction so debit and credit are atomic. Invariant: total money is constant. Seed 20 accounts with 10,000 each.
- `sandbox/signing.py`: `sign(payload: bytes) -> bytes` and `verify(payload, sig) -> bool` using OpenSSL `pkeyutl -sign` with the ML-DSA-65 key (via subprocess). Canonicalize payload as sorted-key JSON: payer, payee, amount, timestamp, nonce.
- `sandbox/txgen.py`: generate N=200 transfers (seeded random) with a 5% tampered set (amount altered after signing) to prove rejection.
- Route: `POST /api/tx/run {count, tamper_rate}` returns `TxResult`. Success criteria: `ledger_balanced == true` and `rejected_bad_signature` equals the number tampered.
- Transactions should flow through the TLS path of the active policy: if the handshake for the needed channel fails, count as `failed_connection` and do not touch the ledger.

### 10.3 AI council (`backend/ai/council.py`)

Three agents, each returns strict JSON validated by Pydantic. Retry once on parse failure, then use fallback JSON.

1. **Proposer:** input is the risk list, graph summary and the failing handshake result. Output is a list of `Policy` objects plus reasoning.
2. **Reviewer:** input is the proposer's policies. It critiques each against compatibility and operational concerns, and returns objections and suggested changes.
3. **Adjudicator:** reads both and outputs the final recommended `Policy` list. Then **the code runs `rules.validate_policy` on each**. If any violation occurs, feed the violations back once for a revision. If still invalid, drop to the deterministic default policy.

Key expected behavior: the council must identify ch\_07 (legacy partner) as the compatibility blocker and propose an exception or hybrid\_preferred fallback instead of hybrid\_only. Include this in the prompt context so it is findable, and store a fallback JSON showing exactly this.

Route: `POST /api/council/run` returns `{proposal, review, final_policies, violations}`.

### 10.4 Orchestration (`backend/orchestrator.py`)

`run_pipeline(z_years=10.0) -> dict` executes in order:

1. Load CBOM, build graph, score risk (Aarav's functions).
2. Scenario A, **classical**: run handshakes for all channels with classical policy. Record.
3. Scenario B, **naive hybrid**: apply `hybrid_only` to all channels via `naive_plan`, run handshakes, run transactions. Record failures.
4. Run AI council with scenario B's failures. Get final policies.
5. Run optimizer. Combine its plan with the council's policies, validate both with the rules engine.
6. Scenario C, **optimized**: apply policies phase by phase, run handshakes and transactions after each phase. Record.
7. Return list of `ScenarioResult`, plus plan, policies and council output.

Route: `POST /api/pipeline/run`. Cache the last result to `data/results/last_run.json` so the frontend can load instantly during the demo.

## 11. Frontend (four views)

| View | Owner | Content |
| --- | --- | --- |
| 1. Graph | Aarav | Cytoscape graph of 10 services. Edges colored by band (red, amber, green). Click an edge to see its risk, blast radius and highlight affected nodes. |
| 2. Risk | Aarav | Ranked table of channels, the Z slider (5 to 20 years), and the optimizer result as a phase timeline with a naive vs optimized bar chart. |
| 3. Council | Shreyash | Three columns: proposal, review, final policies. Rule violations shown as red badges. A "Run council" button. |
| 4. Results | Shreyash | Handshake table (success, group, latency), transaction results, and the 3-scenario comparison chart. |

Use a shared `src/api.ts` with typed fetch functions. Add a top-level **"Run full pipeline"** button that calls `/api/pipeline/run` and shows a progress indicator.

## 12. Benchmark scenarios (measured, reproducible)

`scripts/run_benchmarks.py` runs each scenario 5 times and reports mean and standard deviation. Record machine specs in the output file.

| Scenario | Policy | Expected outcome |
| --- | --- | --- |
| classical | all X25519 / RSA | 100% handshakes succeed, 0% quantum-safe, highest residual risk |
| naive\_hybrid | all hybrid\_only | ch\_07 fails, downtime events > 0, some transactions fail |
| optimized | council + optimizer policy | no handshake failures, high risk-weighted quantum-safe fraction, ch\_07 in accepted-risk list |

Metrics: handshake success rate, risk-weighted quantum-safe fraction (sum of risk of hybrid channels divided by total risk), residual risk (sum of risk of unprotected channels), downtime events, handshake latency (p50, p95), transactions committed, tampered rejected. Do **not** claim PQC is faster. Report the real latency difference and the larger key and ciphertext sizes honestly.

## 13. Schedule

All times IST.

### Dec 8 (today): core engines

| Time | Aarav | Shreyash |
| --- | --- | --- |
| By 11 AM | Repo, `schemas.py`, `topology.json`, `cbom.json` (joint, push to GitHub) | Same, plus Docker Compose skeleton |
| By 2 PM | CBOM parser, graph, blast radius | **Gate:** OpenSSL 3.5 container working, classical and hybrid handshake succeed |
| By 6 PM | Risk scoring and tests | Naive failure experiment, `runner.py` |
| By 11 PM | `rules.py`, basic API routes | Proposer and reviewer agents with fallbacks |

**EOD:** engines run independently with unit tests, real handshake results saved.

### Dec 9: integration

| Time | Aarav | Shreyash |
| --- | --- | --- |
| By 3 PM | Optimizer plus naive baseline | Adjudicator, ledger, signing |
| By 3 PM (joint) | First integration: orchestrator calls engine functions |  |
| By 8 PM | `/api/optimize`, `/api/validate`, diff | Transaction generator, policy-to-sandbox wiring |
| By 11 PM | Frontend views 1 and 2 scaffolding | Full `run_pipeline()` working end to end |

**EOD:** complete backend pipeline works from one command. No disconnected subsystems.

### Dec 10: submission

| Time | Task |
| --- | --- |
| By 2 PM | Frontend integration (all four views call real APIs) |
| By 5 PM | **Feature freeze.** Bug fixes only |
| By 6 PM | Benchmarks run, charts final, results verified |
| By 8 PM | README, architecture diagram, demo video recorded |
| By 9 PM | **Submit** |

## 14. Demo script (3 to 4 minutes)

1. **Discover:** import the CBOM and show quantum-vulnerable channels.
2. **Analyze:** click ch\_04, show its risk and blast radius. Drag the Z slider to show the ranking change.
3. **Show failure:** apply the naive hybrid-only policy. The legacy partner handshake fails for real.
4. **Deliberate:** run the AI council. It flags ch\_07 as the blocker and proposes alternatives. Rules engine validates.
5. **Optimize:** show the migration phases from CP-SAT with budget and prerequisites.
6. **Validate:** run the optimized config. Handshakes succeed, 200 transactions commit, tampered ones are rejected, the ledger balances.
7. **Compare:** show the three-scenario chart with measured numbers.

## 15. Acceptance checklist (definition of done)

- [ ] `docker compose up` starts all four sandbox containers
- [ ] Classical, hybrid success and naive failure handshakes are reproducible
- [ ] CBOM loads and risk scores appear with red, amber, green bands
- [ ] Changing Z changes the ranking (tested)
- [ ] Blast radius for any channel returns correct affected nodes (tested)
- [ ] Rules engine flags `hybrid_only` on ch\_07 (tested)
- [ ] Optimizer returns a feasible plan that respects budget and prerequisites
- [ ] Council returns valid JSON with fallback working offline
- [ ] Ledger stays balanced after 200 transactions; tampered payloads are rejected
- [ ] One-command full pipeline run returns three scenario results
- [ ] Four frontend views work against real APIs
- [ ] README with setup steps, architecture diagram, honest limitations
- [ ] Demo video recorded

## 16. Risks and fallbacks

| Risk | Fallback |
| --- | --- |
| OpenSSL 3.5 ML-KEM not working in Docker | Use OQS provider image, or liboqs-python for KEM tests; record real timings either way |
| ML-DSA via OpenSSL CLI fails | Use liboqs-python for signing |
| LLM API down or slow | Load `ai/fallbacks/*.json`; label results clearly as cached in the UI |
| CP-SAT slow or infeasible | Raise budget per phase, then fall back to a greedy risk-sorted heuristic and say so |
| Frontend runs late | Prioritize views 1, 3 and 4. Use simple tables instead of fancy charts |
| Integration bugs | Run `run_pipeline()` from the CLI first. The UI is only a viewer |

## 17. Instructions for an LLM building this project

If you are an LLM given this document, follow this order and do not skip ahead:

1. Create the repository structure from Section 5.
2. Write `schemas.py` exactly from Section 8.
3. Generate `data/topology.json` and `data/cbom.json` from Sections 6 and 7.
4. Implement and test `engine/` modules in this order: cbom, graph, risk, rules, optimizer.
5. Implement the sandbox: Dockerfile, certs script, compose file, `runner.py`. Verify the three handshake experiments before writing anything that depends on them.
6. Implement ledger, signing and txgen.
7. Implement the council with fallbacks, then the orchestrator.
8. Add FastAPI routes from Sections 9.7, 10.2 and 10.3.
9. Build the four frontend views.
10. Write benchmarks and README.

Rules for the builder: write pytest tests for every engine function, keep functions pure where possible, never hardcode secrets, never invent crypto, check library versions with a command before using an API, and when anything in this spec conflicts with what actually works on the machine, choose the working option and note the change in the README.

## 18. Honest limitations to state in the README and pitch

- The bank topology and CBOM are synthetic.
- Benchmarks come from one laptop and are not production numbers.
- Hybrid PQC has larger keys and ciphertexts than classical; we measure and report this.
- The AI council is advisory. Final decisions come from the rules engine and optimizer.
- Standards and timelines (NIST, RBI) should be re-checked before presenting.
