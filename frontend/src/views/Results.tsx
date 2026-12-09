import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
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
          No full pipeline run cached yet. Click{" "}
          <strong className="text-cyan-300">Run full pipeline</strong> in the header to
          execute real OpenSSL 3.5+ handshakes and ML-DSA-65 banking transactions.
        </p>
      </div>
    );
  }

  const activeScenario = pipeline.scenarios.find((s) => s.name === scenarioTab);
  const handshakes = pipeline.handshakes[scenarioTab] ?? [];
  const txToShow = standaloneTx ?? activeScenario?.tx ?? null;

  const chartData = pipeline.scenarios.map((s) => ({
    scenario: s.name,
    "Handshake Success %": Number((s.handshake_success_rate * 100).toFixed(1)),
    "Quantum-Safe %": Number((s.quantum_safe_fraction * 100).toFixed(1)),
    "Residual Risk": Number(s.residual_risk.toFixed(1)),
  }));

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {pipeline.scenarios.map((s) => (
          <div
            key={s.name}
            className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2"
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold uppercase tracking-wide text-white">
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
                {s.downtime_events} downtime
              </span>
            </div>
            <div className="grid grid-cols-3 gap-2 text-xs pt-1">
              <div>
                <div className="text-slate-400">Success</div>
                <div className="text-base font-bold text-white">
                  {(s.handshake_success_rate * 100).toFixed(0)}%
                </div>
              </div>
              <div>
                <div className="text-slate-400">PQ Share</div>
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
          <h3 className="text-sm font-semibold text-white mb-2">
            Three-Scenario Comparison (Measured Sandbox + Risk Weighting)
          </h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="scenario" stroke="#94a3b8" fontSize={12} />
                <YAxis stroke="#94a3b8" fontSize={12} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    borderColor: "#334155",
                    fontSize: 12,
                  }}
                />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="Handshake Success %" fill="#38bdf8" radius={[4, 4, 0, 0]} />
                <Bar dataKey="Quantum-Safe %" fill="#10b981" radius={[4, 4, 0, 0]} />
                <Bar dataKey="Residual Risk" fill="#f59e0b" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">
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
                <div className="text-base font-bold text-white">
                  {txToShow.ledger_balanced ? "TRUE" : "FALSE"}
                </div>
              </div>
            </div>
          )}

          <p className="text-[11px] text-slate-400 leading-relaxed">
            Honest note: Hybrid X25519MLKEM768 keys/ciphertexts are larger (~1.1 KB public
            key / ciphertext) than classical X25519 (32 bytes); measured p50/p95 latencies
            reflect local OpenSSL 3.5+ execution.
          </p>
        </div>
      </div>

      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <h3 className="text-sm font-semibold text-white">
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
                  <td className="py-2 pr-3 font-mono text-white">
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
