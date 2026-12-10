import { useEffect, useState } from "react";
import { ShieldCheck, Play, Loader2 } from "lucide-react";
import { api, PipelineResponse, InventoryInput, InventoryPreview, MigrationStrategy } from "./api";
import GraphView from "./views/Graph";
import InventoryUpload from "./views/InventoryUpload";
import RiskView from "./views/Risk";
import CouncilView from "./views/Council";
import ResultsView from "./views/Results";

type TabId = "graph" | "risk" | "council" | "results";

export default function App() {
  const [tab, setTab] = useState<TabId>("graph");
  const [zYears, setZYears] = useState<number>(10);
  const [strategy, setStrategy] = useState<MigrationStrategy>('balanced');
  const [budget, setBudget] = useState(6);
  const [pipeline, setPipeline] = useState<PipelineResponse | null>(null);
  const [inventory, setInventory] = useState<InventoryInput | null>(null);
  const [preview, setPreview] = useState<InventoryPreview | null>(null);
  const [importing, setImporting] = useState(false);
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

  // Commit settings and their preview together so the displayed plan never
  // belongs to another inventory or parameter set.
  const updateSettings = async (nextZ: number, nextBudget: number, nextStrategy: MigrationStrategy = strategy) => {
    if (running || importing) return;
    if (nextZ === zYears && nextBudget === budget && nextStrategy === strategy) return;
    setError(null);
    if (inventory) {
      setImporting(true);
      try {
        const nextPreview = await api.previewInventory(inventory.cbom, inventory.topology, nextZ, nextBudget, nextStrategy);
        setPreview(nextPreview);
      } catch (err) {
        setError(String(err));
        return;
      } finally {
        setImporting(false);
      }
    }
    setZYears(nextZ);
    setBudget(nextBudget);
    setStrategy(nextStrategy);
    setPipeline(null);
    setStatusMsg(null);
  };

  const handleRunPipeline = async () => {
    setRunning(true);
    setError(null);
    setStatusMsg(
      "Running migration pipeline..."
    );
    try {
      const res = await api.runPipeline({
        ...(inventory ?? {}),
        strategy,
        z_years: zYears,
        budget_per_phase: budget,
        phases: 4,
        tx_count: 200,
        tamper_rate: 0.05,
      });
      setPipeline(res);
      setStatusMsg("Pipeline complete.");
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
              <h1 className="text-lg font-bold tracking-tight text-slate-100">
                Q-MIGRATE
              </h1>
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
                  disabled={importing} onClick={() => setTab(id)}
                  className={`px-3 py-1.5 rounded-md font-medium transition ${
                    tab === id
                      ? "bg-cyan-600 text-white"
                      : "text-slate-300 hover:text-slate-100"
                  }`}
                >
                  {label}
                </button>
              ))}
            </nav>

            <button
              onClick={handleRunPipeline}
              disabled={running || importing}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-60 text-xs font-semibold text-white shadow"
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
            {pipeline && !running && (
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

        <div className="flex items-center justify-between text-xs text-cyan-300"><span>Active inventory: {inventory ? "Custom" : "Demo"}</span>{inventory && <button disabled={running || importing} onClick={() => {setInventory(null); setPreview(null); setPipeline(null); setStatusMsg(null);}}>Use demo inventory</button>}</div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-3 flex flex-wrap items-center gap-3 text-xs">
          <label htmlFor="strategy" className="font-semibold text-slate-100">Migration strategy</label>
          <select id="strategy" value={strategy} disabled={running || importing} className="bg-slate-950 border border-slate-700 rounded p-2" onChange={e => void updateSettings(zYears, budget, e.target.value as MigrationStrategy)}>
            <option value="balanced">Balanced</option><option value="security">Security first</option><option value="cost">Effort smoothing</option><option value="continuity">Business continuity</option>
          </select>
        </div>
        {tab === "graph" && <InventoryUpload strategy={strategy} preview={preview} zYears={zYears} budget={budget} onImport={(input, data) => {setInventory(input); setPreview(data); setPipeline(null); setStatusMsg(null);}} running={running} setImportBusy={setImporting} />}
        {tab === "graph" && <GraphView zYears={zYears} pipeline={pipeline} preview={preview} />}
        {tab === "risk" && <RiskView pipeline={pipeline} strategy={strategy} zYears={zYears} onApplySettings={(z, b) => updateSettings(z, b)} budget={budget} preview={preview} running={running || importing} />}
        {tab === "council" && <CouncilView zYears={zYears} pipeline={pipeline} custom={!!inventory} />}
        {tab === "results" && <ResultsView pipeline={pipeline} />}
      </main>
    </div>
  );
}
