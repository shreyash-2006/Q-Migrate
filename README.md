# Q-MIGRATE

> *Q-MIGRATE finds a bank's quantum-vulnerable channels, predicts what breaks during migration, computes the safest order to fix them, then proves it with real PQC handshakes and transactions.*

Q-MIGRATE helps a bank transition from quantum-vulnerable cryptography (`RSA-2048`, `ECDHE-P256`) to post-quantum cryptography (hybrid `X25519MLKEM768` TLS 1.3 key exchange and `ML-DSA-65` signatures). It ingests a synthetic Cryptographic Bill of Materials (CBOM), computes Mosca-based quantum risk and graph blast radius, runs a three-agent advisory AI council, solves a constrained phased migration schedule with Google OR-Tools CP-SAT, and validates classical vs. naive hybrid vs. optimized migrations using real OpenSSL 3.5+ handshakes and atomic SQLite banking transactions.

## Architecture

```mermaid
flowchart LR
  CBOM["CBOM + Topology JSON"] --> Engine["Backend Engine<br/>(Graph, Mosca Risk, Rules, CP-SAT)"]
  Engine --> Council["AI Council<br/>(Proposer -> Reviewer -> Adjudicator)"]
  Council --> Rules["Deterministic Rules Engine (R1-R5)"]
  Rules --> Orch["Central Orchestrator"]
  Orch --> Sandbox["OpenSSL 3.5+ Sandbox<br/>(Docker Compose or Local Fallback)"]
  Orch --> Ledger["ML-DSA-65 Signing + SQLite Ledger"]
  Orch --> API["FastAPI Backend (:8000)"]
  API --> UI["React + Vite + Cytoscape + Recharts (:5173)"]
```

## Mosca Risk Formula

For each channel $c = (u, v)$ with data shelf life $X$ years, migration effort proxy $Y$, and quantum threat horizon $Z$ years (default $10$, slider $5\text{--}20$):

- $\text{mosca\_gap} = X + Y - Z$
- $\text{urgency} = \text{clamp}((\text{mosca\_gap} + 5) / 20,\ 0,\ 1)$
- $\text{crit} = (\text{criticality}(u) + \text{criticality}(v)) / 20$
- $\text{blast} = \dfrac{\sum_{n \in \{v\} \cup \{u\} \cup \text{ancestors}(u)} \text{criticality}(n)}{\sum_{n \in V} \text{criticality}(n)}$
- $\text{risk\_score} = 100 \times \text{crit} \times (0.6 \cdot \text{urgency} + 0.4 \cdot \text{blast})$
- Band: `red` if $\ge 60$, `amber` if $\ge 30$, else `green`.

## Setup & Running

### 1. Backend Environment

```bash
python -m pip install -r requirements.txt
cp .env.example .env
```

Set `ANTHROPIC_API_KEY` and `LLM_MODEL` in `.env` for live AI council calls, or leave `ANTHROPIC_API_KEY` blank to run offline using `backend/ai/fallbacks/*.json`.

### 2. PQC Sandbox (Docker or Local OpenSSL 3.5+)

With Docker installed:

```bash
bash sandbox/gen_certs.sh
docker compose up -d --build
```

When Docker is unavailable on the host, `backend/sandbox/runner.py` (`SANDBOX_MODE=auto`) automatically runs real local `openssl s_server` and `openssl s_client` processes using the host OpenSSL `3.5.4+` binary (`X25519MLKEM768` and `ML-DSA-65`).

Run the three baseline handshake experiments (`classical`, `hybrid`, `naive_failure`):

```bash
python -m backend.sandbox.runner
```

### 3. Start Backend API & Frontend UI

```bash
# Terminal 1: FastAPI backend
uvicorn backend.main:app --reload --port 8000

# Terminal 2: React frontend
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

### 4. Tests & Benchmarks

```bash
python -m pytest backend/tests -v
python -m scripts.run_benchmarks --runs 5 --tx-count 200
```

## Honest Limitations

- The 10-service bank topology and CBOM (`data/topology.json`, `data/cbom.json`) are synthetic.
- Benchmark latency and throughput figures are measured on a single developer laptop and are not production SLA numbers.
- Hybrid PQC (`X25519MLKEM768`) and `ML-DSA-65` have significantly larger public keys, signatures, and ciphertexts than classical `X25519`/`RSA-2048`; we measure and report real latencies rather than claiming PQC is faster.
- The AI council is strictly advisory; deterministic compatibility rules (`backend/engine/rules.py`) and the CP-SAT optimizer (`backend/engine/optimizer.py`) enforce final safety constraints.
- Cryptographic standards and regulatory migration timelines (NIST, RBI) should be verified before operational use.
