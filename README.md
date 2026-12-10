# Q-MIGRATE

**A post-quantum cryptography migration orchestrator for banking infrastructure.**

Q-MIGRATE converts a cryptographic inventory into a risk-ranked, compatibility-aware migration plan and validates that plan through real TLS handshakes and signed banking transactions in an isolated sandbox.

A bank cannot simply replace every classical cryptographic channel at once: legacy clients, migration dependencies, limited engineering capacity and service continuity constrain the rollout. Q-MIGRATE brings those constraints into a single workflow.

## Workflow

```mermaid
flowchart TD
    A[CBOM + network topology] --> B[Dependency graph and quantum risk]
    B --> C[Classical and naive hybrid baselines]
    C --> D[AI Council and rule validation]
    D --> E[Hybrid TLS preflight]
    E --> F[CP-SAT migration planner]
    F --> G[Phase-by-phase sandbox validation]
    G --> H{Phase passes?}
    H -->|Yes| I[Commit phase]
    H -->|No| J[Rollback and recovery proposal]
    I --> K[Final scenario and ledger results]
    J --> K
```

| Component | Implementation |
| --- | --- |
| Inventory and graph | Custom CBOM-lite JSON, topology JSON, NetworkX and Cytoscape |
| Quantum risk | Mosca-inspired urgency, service criticality and weighted blast radius |
| Policy review | Proposer, Reviewer and Adjudicator; deterministic compatibility validation |
| Migration scheduling | Google OR-Tools CP-SAT with effort, eligibility and dependency constraints |
| TLS sandbox | OpenSSL 3.5+; classical X25519 and hybrid X25519MLKEM768 |
| Transaction simulation | ML-DSA-65 signatures, tamper detection and atomic SQLite ledger updates |
| Interface | React, TypeScript, Vite and Recharts; FastAPI backend |

## Quick start

### Prerequisites

- Python with pip
- Node.js and npm
- OpenSSL 3.5+ on PATH, with X25519MLKEM768 and ML-DSA-65 support
- Docker Compose (optional, for the default containerized sandbox)

From the repository root:

```bash
python -m pip install -r requirements.txt
```

Create a local environment file using `.env.example` (PowerShell: `Copy-Item .env.example .env`; Bash: `cp .env.example .env`).

Configure `ANTHROPIC_API_KEY` and `LLM_MODEL` for live council deliberation. Leave the key empty for offline operation.

Set `SANDBOX_MODE=local` for local OpenSSL execution or `auto` to select the available sandbox. For the Docker-backed demo, generate certificates and start the containers:

```bash
bash sandbox/gen_certs.sh
docker compose up -d --build
```

Start the backend:

```bash
python -m uvicorn backend.main:app --env-file .env --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open [Q-MIGRATE](http://localhost:5173). API documentation is available at [localhost:8000/docs](http://localhost:8000/docs).

## Using the workbench

1. **Graph:** Use the built-in demo bank or upload a CBOM and network topology. Inspect channels, algorithms, service criticality, client capabilities and blast radius.
2. **Risk & Plan:** Adjust the quantum threat horizon and phase effort budget, apply settings, and select a migration strategy. Inspect the ranked channels and preliminary schedule.
3. **AI Council:** Inspect proposed policies, objections, suggested changes, adjudication and rule violations. For a custom inventory, use the full pipeline to generate council results.
4. **Run full pipeline:** Execute classical and naive baselines, council review, hybrid preflight, optimization and phased validation.
5. **Sandbox Results:** Inspect negotiated TLS groups, handshake latency, phase commitments or rollbacks, residual risk and ledger integrity.

The active custom inventory remains selected while navigating and adjusting migration settings. Running the pipeline does not force a tab change.

### Example inventories

| Dataset | Files |
| --- | --- |
| Demo bank | `data/cbom.json`, `data/topology.json` |
| Custom test bank | `data/custom-test/cbom.json`, `data/custom-test/topology.json` |

The supported format is the repository's CBOM-lite schema, not a general-purpose ingestion engine for arbitrary CycloneDX documents. Channel identifiers and service identifiers must be unique; channel endpoints and prerequisite references must resolve to the uploaded inventory.

## Risk model

For a channel from service $u$ to service $v$, define:

- $X$: data sensitivity lifetime in years
- $Y$: migration effort used as a migration-time proxy
- $Z$: assumed quantum threat horizon in years

The Mosca gap and normalized urgency are

$$
M=X+Y-Z, \qquad U=\operatorname{clamp}\left(\frac{M+5}{20},0,1\right).
$$

Let $C(n)$ be service criticality, and let $A$ contain the channel endpoints and the ancestors of its source in the dependency graph.

$$
B=\frac{\sum_{n\in A} C(n)}{\sum_{n\in V} C(n)}, \qquad K=\frac{C(u)+C(v)}{20}.
$$

The risk score is

$$
R=100K(0.6U+0.4B).
$$

Risk bands: **red** at 60 or above, **amber** from 30 to below 60, and **green** below 30.

This is a prioritization heuristic rather than an estimate of attack probability. The migration effort proxy should be calibrated before interpreting the Mosca gap as a real-world time estimate.

## Migration optimization and execution

The planner prioritizes migration coverage, then optimizes risk exposure, peak effort, blast-radius exposure and measured latency overhead according to the chosen strategy:

| Strategy | Primary preference |
| --- | --- |
| Security first | Earlier migration of high-risk channels |
| Balanced | Risk, effort, continuity and latency |
| Effort smoothing | Distribution of effort across phases |
| Business continuity | Reduced blast-radius exposure |

Legacy-only channels and channels that fail hybrid preflight are excluded from hybrid migration. Eligible channels are allocated to phases subject to capacity and prerequisites.

The orchestrator tests each candidate phase against the active configuration. It commits a phase only when all tested handshakes succeed and scheduled hybrid channels negotiate an ML-KEM group. A failed candidate phase is rolled back in the sandbox; subsequent phases stop and a recovery schedule is proposed for review.

The AI Council is advisory. Rule validation, sandbox measurements and the executable schedule determine which migrations proceed. Rule-based mode is available without external LLM calls: custom inventory policies are generated from the active input, while the demo can use predefined response fixtures.

## Demonstration results

The custom test inventory contains seven services and six TLS channels, including one legacy-only settlement partner. The following results were observed in a local prototype walkthrough with a 10-year threat horizon and phase effort budget of 6.

| Metric | Classical | Naive hybrid | Optimized |
| --- | ---: | ---: | ---: |
| Successful TLS handshakes | 6/6 | 5/6 | 6/6 |
| Failed TLS handshakes | 0 | 1 | 0 |
| Risk-weighted PQ coverage | 0% | 84.1% | 84.1% |
| Residual risk | 191.2 | 30.4 | 30.4 |

The optimized scenario retained classical connectivity for the legacy partner and successfully negotiated X25519MLKEM768 for the other five channels. In the displayed ML-DSA-65 ledger simulation, 190 of 200 transactions committed, all 10 intentionally tampered transactions were rejected, no TLS connection failures were reported, and the ledger remained balanced.

These figures describe a controlled synthetic workload. Risk-weighted PQ coverage is the fraction of modeled risk associated with successfully negotiated hybrid key exchange, not the percentage of all cryptographic assets protected.

## Tests and benchmarks

```bash
python -m pytest backend/tests -v
python -m backend.sandbox.runner
python -m scripts.run_benchmarks --runs 5 --tx-count 200
```

The test suite covers inventory validation, graph and risk calculations, optimizer constraints, council outputs, sandbox handshakes, transaction integrity and orchestration. It includes mocked phase-failure and custom-inventory routing tests as well as local sandbox execution tests.

## Scope

Q-MIGRATE is a hackathon prototype, not a production banking deployment system. Uploaded inventories model declared dependencies and capabilities; custom TLS experiments use isolated local endpoints rather than connecting to the actual services named in the inventory. Transaction and rollout results do not establish production availability or regulatory compliance. Classical exceptions retain quantum exposure, and hybrid key exchange alone does not migrate TLS authentication signatures. Production deployment requires organization-specific discovery, interoperability testing, security review and operational approval.
