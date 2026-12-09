import { useEffect, useState } from "react";
import { ShieldCheck, Play, Loader2 } from "lucide-react";
import { api, PipelineResponse } from "./api";
import GraphView from "./views/Graph";
import RiskView from "./views/Risk";
import CouncilView from "./views/Council";
import ResultsView from "./views/Results";

type TabId = "graph" | "risk" | "council" | "results";

export default function App() {
  const [tab, setTab] = useState<TabId>("graph");
  const [zYears, setZYears] = useState<number>(10);
  const [pipeline, setPipeline] = useState<PipelineResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getLastPipeline()
      .then((res) => setPipeline(res))
      .catch(() => {
        // No cached pipeline run yet; user can run one from header
      });
  }, []);

  const handleRunPipeline = async () => {
    setRunning(true);
    setError(null);
    setStatusMsg(
      "Running Classical, Naive Hybrid, AI Council, CP-SAT Optimizer, and Optimized PQC Sandbox..."
    );
    try {
      const res = await api.runPipeline({
        z_years: zYears,
        budget_per_phase: 6,
        phases: 4,
        tx_count: 200,
        tamper_rate: 0.05,
      });
      setPipeline(res);
      setStatusMsg("Pipeline complete. All 3 scenarios measured and cached.");
      setTab("results");
    } catch (err) {
      setError(String(err));
      setStatusMsg(null);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur sticky top-0 z-20">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-cyan-500/15 border border-cyan-500/40 text-cyan-300">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-white">
                Q-MIGRATE
              </h1>
              <p className="text-xs text-slate-400">
                PQC Risk Intelligence, AI Council & OpenSSL 3.5+ Sandbox
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <nav className="flex bg-slate-950 p-1 rounded-lg border border-slate-800 text-xs">
              {(
                [
                  ["graph", "1. Graph"],
                  ["risk", "2. Risk & Plan"],
                  ["council", "3. AI Council"],
                  ["results", "4. Sandbox Results"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  onClick={() => setTab(id)}
                  className={`px-3 py-1.5 rounded-md font-medium transition ${
                    tab === id
                      ? "bg-cyan-600 text-white"
                      : "text-slate-300 hover:text-white"
                  }`}
                >
                  {label}
                </button>
              ))}
            </nav>

            <button
              onClick={handleRunPipeline}
              disabled={running}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 text-xs font-semibold text-white shadow"
            >
              {running ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Play className="w-4 h-4" />
              )}
              {running ? "Running Pipeline..." : "Run full pipeline"}
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 py-5 space-y-4">
        {statusMsg && (
          <div className="px-4 py-2.5 rounded-lg bg-cyan-950/50 border border-cyan-800/70 text-xs text-cyan-200 flex items-center justify-between">
            <span>{statusMsg}</span>
            {pipeline && (
              <span className="font-mono text-[11px] text-cyan-300">
                Last run: {new Date(pipeline.executed_at_utc).toLocaleTimeString()}
              </span>
            )}
          </div>
        )}

        {error && (
          <div className="px-4 py-2.5 rounded-lg bg-red-950/60 border border-red-800 text-xs text-red-200">
            {error}
          </div>
        )}

        {tab === "graph" && <GraphView zYears={zYears} pipeline={pipeline} />}
        {tab === "risk" && <RiskView zYears={zYears} onChangeZ={setZYears} />}
        {tab === "council" && <CouncilView zYears={zYears} pipeline={pipeline} />}
        {tab === "results" && <ResultsView pipeline={pipeline} />}
      </main>
    </div>
  );
}
