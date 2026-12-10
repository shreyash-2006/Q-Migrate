import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line, LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, PipelineResponse, TxResult } from "../api";

interface ResultsViewProps {
  pipeline: PipelineResponse | null;
}

export default function ResultsView({ pipeline }: ResultsViewProps) {
  const [scenarioTab, setScenarioTab] = useState<
    "classical" | "naive_hybrid" | "optimized"
  >("optimized");
  const [phaseIndex, setPhaseIndex] = useState(0);
  const [standaloneTx, setStandaloneTx] = useState<TxResult | null>(null);
  const [txLoading, setTxLoading] = useState(false);

  const handleRunTx = async () => {
    setTxLoading(true);
    try {
      const res = await api.runTx(200, 0.05);
      setStandaloneTx(res);
    } finally {
      setTxLoading(false);
    }
  };

  if (!pipeline) {
    return (
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-8 text-center space-y-3">
        <p className="text-sm text-slate-300">
          No results yet. Run the full pipeline.
        </p>
      </div>
    );
  }

  const rollout = (pipeline.phase_rollout ?? []).filter(p => typeof p.residual_risk === "number");
  const phase = rollout[Math.min(phaseIndex, Math.max(0, rollout.length - 1))];
  const curve = [{phase: 0, risk: pipeline.scenarios.find(s => s.name === "classical")?.residual_risk ?? 0}, ...rollout.map(p => ({phase: p.phase, risk: p.residual_risk}))];
  const activeScenario = pipeline.scenarios.find((s) => s.name === scenarioTab);
  const handshakes = pipeline.handshakes[scenarioTab] ?? [];
  const txToShow = standaloneTx ?? activeScenario?.tx ?? null;

  const chartData = pipeline.scenarios.map((s) => ({
    scenario: s.name,
    "Handshake Success %": Number((s.handshake_success_rate * 100).toFixed(1)),
    "Risk-weighted PQ %": Number((s.quantum_safe_fraction * 100).toFixed(1)),
    "Residual Risk": Number(s.residual_risk.toFixed(1)),
  }));

  return (
    <div className="space-y-4">
      {pipeline.preflight && <section className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2">
        <h3 className="font-semibold text-slate-100">Sandbox preflight - {{balanced: "Balanced", security: "Security first", cost: "Effort smoothing", continuity: "Business continuity"}[pipeline.strategy ?? "balanced"]}</h3>
        
        <div className="flex flex-wrap gap-2">{pipeline.preflight.map(h => {
          const eligible = h.success && !!h.negotiated_group?.toUpperCase().includes("MLKEM");
          return <span key={h.channel_id} className={eligible ? "text-xs text-emerald-300" : "text-xs text-amber-300"}>{h.channel_id}: {eligible ? "eligible" : "excluded"}</span>;
        })}</div>
      </section>}
      {phase && <section className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
        <h3 className="font-semibold text-slate-100">Validated migration rollout</h3>
        <div className="flex flex-wrap gap-2">
          {rollout.map((p,i) => <button key={p.phase} onClick={() => setPhaseIndex(i)} className={`px-3 py-1 rounded text-xs border ${i === phaseIndex ? "border-cyan-400 text-cyan-300" : "border-slate-700"}`}>Phase {p.phase}</button>)}
        </div>
        <p className={phase.rolled_back ? "text-red-300" : "text-emerald-300"}>{phase.rolled_back ? "Rolled back - rollout stopped" : "Validated and committed"}</p>
        <p className="text-xs">Attempted: {phase.attempted_channels.join(", ")} | Effort: {phase.effort}/{pipeline.budget_per_phase}</p>
        <p className="text-xs">Committed: {phase.committed_channels.join(", ") || "None"} | Residual risk: {phase.residual_risk} | Handshake success: {(phase.handshake_success_rate*100).toFixed(0)}%</p>
        <div className="flex flex-wrap gap-2">{pipeline.risks.map(r => <span key={r.channel_id} className={`text-xs px-2 py-1 rounded ${phase.committed_channels.includes(r.channel_id) ? "bg-emerald-950 text-emerald-300" : "bg-slate-800 text-slate-300"}`}>{r.channel_id}</span>)}</div>
        {pipeline.recovery_plan && <div className="text-xs text-amber-300 border border-amber-800 p-2 rounded">
          Recovery proposal (requires review; not executed): {pipeline.recovery_plan.steps.map(s => `Phase ${s.phase}: ${s.channel_ids.join(", ")}`).join(" | ") || "No eligible phases"}
        </div>}
        <div className="h-56"><ResponsiveContainer width="100%" height="100%"><LineChart data={curve}><CartesianGrid strokeDasharray="3 3" stroke="#cfc3b1"/><XAxis dataKey="phase" stroke="#766959"/><YAxis stroke="#766959"/><Tooltip/><Line type="monotone" dataKey="risk" name="Residual risk" stroke="#795b39" strokeWidth={3}/></LineChart></ResponsiveContainer></div>
      </section>}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {pipeline.scenarios.map((s) => (
          <div
            key={s.name}
            className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2"
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold uppercase tracking-wide text-slate-100">
                {s.name.replace("_", " ")}
              </span>
              <span
                className={`px-2 py-0.5 rounded text-xs font-semibold ${
                  s.downtime_events > 0
                    ? "bg-red-500/20 text-red-300"
                    : s.quantum_safe_fraction > 0.5
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "bg-slate-700 text-slate-200"
                }`}
              >
                {s.downtime_events} failed handshakes
              </span>
            </div>
            <div className="grid grid-cols-3 gap-2 text-xs pt-1">
              <div>
                <div className="text-slate-400">Success</div>
                <div className="text-base font-bold text-slate-100">
                  {(s.handshake_success_rate * 100).toFixed(0)}%
                </div>
              </div>
              <div>
                <div className="text-slate-400">Risk-weighted PQ share</div>
                <div className="text-base font-bold text-cyan-300">
                  {(s.quantum_safe_fraction * 100).toFixed(1)}%
                </div>
              </div>
              <div>
                <div className="text-slate-400">Residual</div>
                <div className="text-base font-bold text-amber-300">
                  {s.residual_risk.toFixed(1)}
                </div>
              </div>
            </div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 bg-slate-900 border border-slate-800 rounded-xl p-4">
          <h3 className="text-sm font-semibold text-slate-100 mb-2">
            Migration comparison
          </h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e1d8ca" />
                <XAxis dataKey="scenario" stroke="#766959" fontSize={12} />
                <YAxis stroke="#766959" fontSize={12} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#fffefa",
                    borderColor: "#cfc3b1",
                    fontSize: 12,
                  }}
                />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="Handshake Success %" fill="#9b7955" radius={[4, 4, 0, 0]} />
                <Bar dataKey="Risk-weighted PQ %" fill="#52805e" radius={[4, 4, 0, 0]} />
                <Bar dataKey="Residual Risk" fill="#c09550" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-100">
              ML-DSA-65 Ledger Simulation
            </h3>
            <button
              onClick={handleRunTx}
              disabled={txLoading}
              className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-cyan-300 border border-slate-700"
            >
              {txLoading ? "Running..." : "Run 200 Tx"}
            </button>
          </div>

          {txToShow && (
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div className="bg-slate-950 p-2.5 rounded border border-slate-800">
                <div className="text-slate-400">Committed / Total</div>
                <div className="text-base font-bold text-emerald-300">
                  {txToShow.committed} / {txToShow.total}
                </div>
              </div>
              <div className="bg-slate-950 p-2.5 rounded border border-slate-800">
                <div className="text-slate-400">Tampered Rejected</div>
                <div className="text-base font-bold text-amber-300">
                  {txToShow.rejected_bad_signature}
                </div>
              </div>
              <div className="bg-slate-950 p-2.5 rounded border border-slate-800">
                <div className="text-slate-400">Failed TLS Conn</div>
                <div className="text-base font-bold text-red-300">
                  {txToShow.failed_connection}
                </div>
              </div>
              <div className="bg-slate-950 p-2.5 rounded border border-slate-800">
                <div className="text-slate-400">Ledger Balanced</div>
                <div className="text-base font-bold text-slate-100">
                  {txToShow.ledger_balanced ? "TRUE" : "FALSE"}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <h3 className="text-sm font-semibold text-slate-100">
            TLS Handshake Verification Table
          </h3>
          <div className="flex gap-2 text-xs">
            {(["classical", "naive_hybrid", "optimized"] as const).map((tab) => (
              <button
                key={tab}
                onClick={() => {
                  setScenarioTab(tab);
                  setStandaloneTx(null);
                }}
                className={`px-3 py-1 rounded-lg border ${
                  scenarioTab === tab
                    ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                    : "border-slate-700 text-slate-300"
                }`}
              >
                {tab}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr>
                <th className="py-2 pr-3">Channel</th>
                <th className="py-2 pr-3">Client Groups</th>
                <th className="py-2 pr-3">Server Groups</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3">Negotiated Group</th>
                <th className="py-2 pr-3">Latency</th>
                <th className="py-2">Error</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {handshakes.map((h) => (
                <tr key={h.channel_id}>
                  <td className="py-2 pr-3 font-mono text-cyan-300">{h.channel_id}</td>
                  <td className="py-2 pr-3 font-mono">{h.client_groups}</td>
                  <td className="py-2 pr-3 font-mono">{h.server_groups}</td>
                  <td className="py-2 pr-3">
                    <span
                      className={`px-2 py-0.5 rounded font-semibold ${
                        h.success
                          ? "bg-emerald-500/20 text-emerald-300"
                          : "bg-red-500/20 text-red-300"
                      }`}
                    >
                      {h.success ? "PASS" : "FAIL"}
                    </span>
                  </td>
                  <td className="py-2 pr-3 font-mono text-slate-100">
                    {h.negotiated_group ?? "-"}
                  </td>
                  <td className="py-2 pr-3">
                    {h.latency_ms !== null ? `${h.latency_ms} ms` : "-"}
                  </td>
                  <td className="py-2 text-red-300 truncate max-w-xs">
                    {h.error ?? "-"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
