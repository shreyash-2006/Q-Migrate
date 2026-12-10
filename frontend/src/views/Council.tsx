import { useEffect, useState } from "react";
import { api, CouncilResponse, PipelineResponse } from "../api";

interface CouncilViewProps {
  custom: boolean;
  zYears: number;
  pipeline: PipelineResponse | null;
}

export default function CouncilView({ zYears, pipeline, custom }: CouncilViewProps) {
  const [council, setCouncil] = useState<CouncilResponse | null>(
    pipeline?.council ?? null
  );
  const [loading, setLoading] = useState(false);
  const [useFallback, setUseFallback] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (pipeline?.council) {
      setCouncil(pipeline.council);
    }
  }, [pipeline]);

  const handleRunCouncil = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.runCouncil(useFallback, zYears);
      setCouncil(res);
    } catch (err) {
      setError(String(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">
            AI Council
          </h2>
        </div>

        <div className="flex items-center gap-3">
          {council?.used_fallback && (
            <span className="px-2.5 py-1 rounded bg-amber-500/15 border border-amber-700/60 text-xs text-amber-300">
              Deterministic Fallback Active
            </span>
          )}
          <label className="flex items-center gap-1.5 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={useFallback}
              onChange={(e) => setUseFallback(e.target.checked)}
              className="accent-cyan-400"
            />
            Offline Fallback
          </label>
          <button
            onClick={handleRunCouncil}
            disabled={loading || custom}
            className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-xs font-semibold text-white"
          >
            {custom ? 'Use full pipeline for custom inventory' : loading ? 'Running Council...' : 'Run council'}
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 bg-red-950/60 border border-red-800 rounded text-xs text-red-200">
          {error}
        </div>
      )}

      {council && council.violations.length > 0 && (
        <div className="bg-red-950/40 border border-red-800 rounded-xl p-3 space-y-1.5">
          <div className="text-xs font-semibold text-red-300">
            Rule Violations Detected
          </div>
          <div className="flex flex-wrap gap-2">
            {council.violations.map((v, idx) => (
              <span
                key={`${v.channel_id}-${v.rule_id}-${idx}`}
                className="px-2.5 py-1 rounded bg-red-500/20 border border-red-700 text-xs text-red-200"
              >
                <strong>{v.rule_id}</strong> ({v.channel_id}): {v.message}
              </span>
            ))}
          </div>
        </div>
      )}

      {!council ? (
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-400">
          No council results yet.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          {/* Column 1: Proposer */}
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-semibold text-cyan-300">1. Proposer</h3>
            <p className="text-xs text-slate-300 bg-slate-950 p-3 rounded-lg border border-slate-800">
              {council.proposal.reasoning}
            </p>
            <div className="space-y-1.5 max-h-96 overflow-y-auto pr-1">
              {council.proposal.policies.map((p) => (
                <div
                  key={p.channel_id}
                  className="bg-slate-950 border border-slate-800 rounded p-2 text-xs"
                >
                  <div className="flex justify-between font-mono">
                    <span className="text-slate-100">{p.channel_id}</span>
                    <span className="text-cyan-300">{p.mode}</span>
                  </div>
                  <div className="text-slate-400 truncate">{p.groups}</div>
                </div>
              ))}
            </div>
          </div>

          {/* Column 2: Reviewer */}
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-semibold text-amber-300">2. Reviewer</h3>
            <p className="text-xs text-slate-300 bg-slate-950 p-3 rounded-lg border border-slate-800">
              {council.review.summary}
            </p>
            <div className="space-y-2">
              <div className="text-xs font-semibold text-slate-400">Objections</div>
              {council.review.objections.length === 0 && <p className="text-xs text-slate-400">No objections reported.</p>}
              {council.review.objections.map((obj, idx) => (
                <div
                  key={idx}
                  className="bg-slate-950 border border-slate-800 rounded p-2.5 text-xs space-y-1"
                >
                  <div className="flex justify-between">
                    <span className="font-mono text-slate-100">{obj.channel_id}</span>
                    <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 uppercase text-[10px]">
                      {obj.severity}
                    </span>
                  </div>
                  <p className="text-slate-300">{obj.issue}</p>
                </div>
              ))}
            </div>
            <div className="space-y-2">
              <div className="text-xs font-semibold text-slate-400">
                Suggested Changes
              </div>
              {council.review.suggested_changes.length === 0 && <p className="text-xs text-slate-400">No policy changes recommended.</p>}
              {council.review.suggested_changes.map((chg, idx) => (
                <div
                  key={idx}
                  className="bg-slate-950 border border-slate-800 rounded p-2.5 text-xs space-y-1"
                >
                  <div className="font-mono text-cyan-300">
                    {chg.channel_id} → {chg.recommended_mode} ({chg.recommended_groups})
                  </div>
                  <p className="text-slate-300">{chg.reason}</p>
                </div>
              ))}
            </div>
          </div>

          {/* Column 3: Adjudicator Final Policies */}
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-emerald-300">
                3. Final Policies
              </h3>
              {council.violations.length === 0 && (
                <span className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[11px]">
                  0 Violations
                </span>
              )}
            </div>
            <p className="text-xs text-slate-300 bg-slate-950 p-3 rounded-lg border border-slate-800">
              {council.adjudication_rationale}
            </p>
            <div className="space-y-1.5 max-h-96 overflow-y-auto pr-1">
              {council.final_policies.map((p) => {
                const policyViolations = council.violations.filter(
                  (v) => v.channel_id === p.channel_id
                );
                return (
                  <div
                    key={p.channel_id}
                    className="bg-slate-950 border border-slate-800 rounded p-2.5 text-xs space-y-1"
                  >
                    <div className="flex justify-between items-center">
                      <span className="font-mono text-slate-100 font-semibold">
                        {p.channel_id}
                      </span>
                      <div className="flex items-center gap-1.5">
                        {policyViolations.map((v, i) => (
                          <span
                            key={i}
                            className="px-1.5 py-0.5 rounded bg-red-500/25 text-red-300 font-semibold"
                          >
                            {v.rule_id}
                          </span>
                        ))}
                        <span
                          className={`px-2 py-0.5 rounded font-semibold ${
                            p.mode === "exception"
                              ? "bg-amber-500/20 text-amber-300"
                              : p.mode === "classical"
                              ? "bg-red-500/20 text-red-300"
                              : "bg-emerald-500/20 text-emerald-300"
                          }`}
                        >
                          {p.mode}
                        </span>
                      </div>
                    </div>
                    <div className="font-mono text-slate-400">{p.groups}</div>
                    <div className="text-slate-300">{p.rationale}</div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
