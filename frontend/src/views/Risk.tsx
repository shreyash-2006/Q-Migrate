import { useEffect, useState } from "react";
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
import { api, MigrationPlan, RiskResult, InventoryPreview, MigrationStrategy, PipelineResponse } from "../api";

interface RiskViewProps {
  strategy: MigrationStrategy;
  pipeline: PipelineResponse | null;
  preview: InventoryPreview | null;
  running: boolean;
  zYears: number;
  onApplySettings: (z: number, budget: number) => Promise<void>;
  budget: number;
}

export default function RiskView({ strategy, pipeline, zYears, onApplySettings, budget, preview, running }: RiskViewProps) {
  const [draftZ, setDraftZ] = useState(zYears);
  const [draftBudget, setDraftBudget] = useState(String(budget));
  useEffect(() => { setDraftZ(zYears); setDraftBudget(String(budget)); }, [zYears, budget]);
  const budgetValue = Number(draftBudget);
  const validBudget = draftBudget.trim() !== "" && Number.isInteger(budgetValue) && budgetValue >= 1 && budgetValue <= 50;
  const changed = draftZ !== zYears || budgetValue !== budget;
  const [selected, setSelected] = useState<string | null>(null);
  const [risks, setRisks] = useState<RiskResult[]>([]);
  const [optimized, setOptimized] = useState<MigrationPlan | null>(null);
  const [naive, setNaive] = useState<MigrationPlan | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    if (pipeline && pipeline.plan.strategy === strategy && pipeline.z_years === zYears && pipeline.budget_per_phase === budget) {setRisks(pipeline.risks); setOptimized(pipeline.plan); setNaive(pipeline.naive_plan); return;}
    if (preview) {setRisks(preview.risks); setOptimized(preview.plan); setNaive(preview.naive); return;}
    Promise.all([
      api.getRisk(zYears),
      api.getOptimizeBaseline(budget, 4, zYears, strategy),
    ])
      .then(([r, opt]) => {
        if (!active) return;
        setRisks(r);
        setOptimized(opt.optimized);
        setNaive(opt.naive);
        setError(null);
      })
      .catch((err) => active && setError(String(err)));
    return () => {
      active = false;
    };
  }, [zYears, budget, preview, strategy, pipeline]);

  const phaseComparisonData = [1, 2, 3, 4].map((phase) => {
    const optStep = optimized?.steps.find((s) => s.phase === phase);
    const naiveStep = naive?.steps.find((s) => s.phase === phase);
    return {
      phase: `Phase ${phase}`,
      "Optimized Effort": optStep?.effort ?? 0,
      "Naive Effort": naiveStep?.effort ?? 0,
    };
  });

  return (
    <div className="space-y-4">

      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">
            Mosca Risk Ranking & CP-SAT Migration Schedule
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-6">
          <label className="text-xs text-slate-300 flex items-center gap-3">
            <span>
              Quantum Threat Horizon (Z):{" "}
              <strong className="text-cyan-300">{draftZ}y</strong>
            </span>
            <input
              type="range"
              min={5}
              max={20}
              step={1}
              value={draftZ}
              disabled={running} onChange={(e) => setDraftZ(Number(e.target.value))}
              className="w-40 accent-cyan-400"
            />
          </label>
          <label className="text-xs text-slate-300 flex items-center gap-2">
            <span>Phase Effort Budget:</span>
            <input
              type="number"
              min={1}
              max={50}
              step={1}
              value={draftBudget}
              disabled={running} onChange={(e) => setDraftBudget(e.target.value)}
              className="w-16 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
            />
          </label>
          <button type="button" disabled={running || !validBudget || !changed} onClick={() => void onApplySettings(draftZ, budgetValue)} className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white font-semibold text-xs disabled:opacity-50">
            {running ? "Please wait..." : "Apply settings"}
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 bg-red-950/60 border border-red-800 rounded text-xs text-red-200">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 overflow-x-auto">
          <h3 className="text-sm font-semibold text-slate-100 mb-3">
            Ranked Channels (Z = {zYears} years)
          </h3>
          <table className="w-full text-xs text-left">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr>
                <th className="py-2 pr-2">Rank</th>
                <th className="py-2 pr-2">Channel</th>
                <th className="py-2 pr-2">Mosca Gap</th>
                <th className="py-2 pr-2">Urgency</th>
                <th className="py-2 pr-2">Blast</th>
                <th className="py-2 pr-2">Risk</th>
                <th className="py-2">Band</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {risks.map((r, i) => (
                <tr key={r.channel_id}>
                  <td className="py-2 pr-2 text-slate-400">#{i + 1}</td>
                  <td className="py-2 pr-2 font-mono text-cyan-300">{r.channel_id}</td>
                  <td className="py-2 pr-2">{r.mosca_gap}y</td>
                  <td className="py-2 pr-2">{r.urgency.toFixed(2)}</td>
                  <td className="py-2 pr-2">{(r.blast_radius * 100).toFixed(1)}%</td>
                  <td className="py-2 pr-2 font-semibold text-slate-100">{r.risk_score}</td>
                  <td className="py-2">
                    <span
                      className={`px-2 py-0.5 rounded uppercase font-semibold ${
                        r.band === "red"
                          ? "bg-red-500/20 text-red-300"
                          : r.band === "amber"
                          ? "bg-amber-500/20 text-amber-300"
                          : "bg-emerald-500/20 text-emerald-300"
                      }`}
                    >
                      {r.band}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="space-y-4">
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-sm font-semibold text-slate-100">
                CP-SAT Phased Rollout ({optimized?.solver_status ?? "..."})
              </h3>
              <span className="text-xs text-slate-400">
                Risk-phase score: {optimized?.objective_value ?? "-"}
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {optimized?.steps.map((step) => (
                <div
                  key={step.phase}
                  className="bg-slate-950 border border-slate-800 rounded-lg p-3"
                >
                  <div className="flex justify-between text-xs mb-2">
                    <span className="font-semibold text-cyan-300">
                      Phase {step.phase}
                    </span>
                    <span className="text-slate-400">
                      Effort {step.effort}/{budget}
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {step.channel_ids.map((cid) => (
                      <button
                        onClick={() => setSelected(cid)}
                        key={cid}
                        className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-700/50 text-xs font-mono text-emerald-200"
                      >
                        {cid} - risk {risks.find(r => r.channel_id === cid)?.risk_score ?? "-"}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>

            {selected && (() => {
              const r = risks.find(r => r.channel_id === selected);
              const step = optimized?.steps.find(s => s.channel_ids.includes(selected));
              if (!r || !step) return null;
              return <div className="mt-3 text-xs bg-slate-950 rounded p-3 space-y-1">
                <p className="font-semibold text-cyan-300">{selected}: Phase {step.phase}</p>
                <p>Risk {r.risk_score}; urgency {r.urgency.toFixed(2)}; blast radius {(r.blast_radius*100).toFixed(1)}%.</p>
                <p>Phase effort: {step.effort}/{budget}.</p>
              </div>;
            })()}
            {optimized && optimized.unmigrated.length > 0 && (
              <div className="mt-3 p-2.5 bg-amber-950/40 border border-amber-800/60 rounded-lg text-xs text-amber-200">
                Accepted-Risk / Unmigrated:{" "}
                <span className="font-mono font-semibold">
                  {optimized.unmigrated.join(", ")}
                </span>{" "}
                (legacy incompatibility or schedule capacity / prerequisites)
              </div>
            )}
          </div>

          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
            <h3 className="text-sm font-semibold text-slate-100 mb-2">
              Naive vs. Optimized Effort per Phase
            </h3>
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={phaseComparisonData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e1d8ca" />
                  <XAxis dataKey="phase" stroke="#766959" fontSize={12} />
                  <YAxis stroke="#766959" fontSize={12} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#fffefa",
                      borderColor: "#cfc3b1",
                      fontSize: 12,
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="Naive Effort" fill="#b94a40" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Optimized Effort" fill="#52805e" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
