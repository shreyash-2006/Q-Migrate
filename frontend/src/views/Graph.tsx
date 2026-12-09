import { useEffect, useRef, useState } from "react";
import cytoscape, { Core } from "cytoscape";
import {
  api,
  BlastResponse,
  ChannelEdge,
  GraphResponse,
  PipelineResponse,
} from "../api";

interface GraphViewProps {
  zYears: number;
  pipeline: PipelineResponse | null;
}

const BAND_COLOR: Record<string, string> = {
  red: "#ef4444",
  amber: "#f59e0b",
  green: "#10b981",
};

export default function GraphView({ zYears, pipeline }: GraphViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);

  const [graph, setGraph] = useState<GraphResponse | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<ChannelEdge | null>(null);
  const [blast, setBlast] = useState<BlastResponse | null>(null);
  const [colorMode, setColorMode] = useState<"risk" | "after">("risk");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getGraph(zYears)
      .then((data) => {
        if (!active) return;
        setGraph(data);
        if (!selectedEdge && data.edges.length > 0) {
          const ch04 = data.edges.find((e) => e.id === "ch_04") ?? data.edges[0];
          setSelectedEdge(ch04);
        }
      })
      .catch((err) => active && setError(String(err)));
    return () => {
      active = false;
    };
  }, [zYears]);

  useEffect(() => {
    if (!selectedEdge) return;
    let active = true;
    api
      .getBlast(selectedEdge.id)
      .then((b) => active && setBlast(b))
      .catch((err) => active && setError(String(err)));
    return () => {
      active = false;
    };
  }, [selectedEdge?.id]);

  useEffect(() => {
    if (!containerRef.current || !graph) return;

    const diffColorById = new Map<string, string>();
    if (pipeline?.diff?.edges) {
      for (const e of pipeline.diff.edges) {
        diffColorById.set(e.channel_id, BAND_COLOR[e.color] ?? "#64748b");
      }
    }

    const elements = [
      ...graph.nodes.map((n) => ({
        data: {
          id: n.id,
          label: `${n.name}\n(crit ${n.criticality})`,
          criticality: n.criticality,
          realContainer: n.real_container ? "yes" : "no",
        },
      })),
      ...graph.edges.map((e) => {
        const band = e.risk?.band ?? "amber";
        const color =
          colorMode === "after" && diffColorById.has(e.id)
            ? diffColorById.get(e.id)!
            : BAND_COLOR[band];
        return {
          data: {
            id: e.id,
            source: e.source,
            target: e.target,
            label: `${e.id} (${e.key_exchange})`,
            color,
          },
        };
      }),
    ];

    cyRef.current?.destroy();
    const cy = cytoscape({
      container: containerRef.current,
      elements,
      layout: { name: "breadthfirst", directed: true, padding: 28, spacingFactor: 1.25 },
      style: [
        {
          selector: "node",
          style: {
            "background-color": "#1e293b",
            "border-color": "#38bdf8",
            "border-width": 2,
            color: "#f8fafc",
            label: "data(label)",
            "font-size": 10,
            "text-wrap": "wrap",
            "text-valign": "center",
            "text-halign": "center",
            width: 82,
            height: 48,
            shape: "round-rectangle",
          },
        },
        {
          selector: 'node[realContainer = "yes"]',
          style: {
            "border-color": "#22d3ee",
            "border-width": 3,
            "background-color": "#0f172a",
          },
        },
        {
          selector: "node.affected",
          style: {
            "background-color": "#7f1d1d",
            "border-color": "#f87171",
            "border-width": 3,
          },
        },
        {
          selector: "edge",
          style: {
            width: 3,
            "line-color": "data(color)",
            "target-arrow-color": "data(color)",
            "target-arrow-shape": "triangle",
            "curve-style": "bezier",
            label: "data(label)",
            "font-size": 9,
            color: "#cbd5e1",
            "text-background-color": "#020617",
            "text-background-opacity": 0.85,
            "text-background-padding": "2px",
          },
        },
        {
          selector: "edge:selected",
          style: {
            width: 5,
          },
        },
      ],
    });

    cy.on("tap", "edge", (evt) => {
      const id = evt.target.id();
      const match = graph.edges.find((e) => e.id === id) ?? null;
      setSelectedEdge(match);
    });

    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [graph, colorMode, pipeline]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes().removeClass("affected");
    if (blast?.affected_services) {
      for (const sid of blast.affected_services) {
        cy.getElementById(sid).addClass("affected");
      }
    }
  }, [blast]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
      <div className="lg:col-span-2 bg-slate-900 border border-slate-800 rounded-xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h2 className="text-lg font-semibold text-white">
              Bank Dependency Graph (10 Services, 10 TLS Channels)
            </h2>
            <p className="text-xs text-slate-400">
              Click any edge to inspect Mosca risk and highlight its blast radius.
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <button
              onClick={() => setColorMode("risk")}
              className={`px-3 py-1.5 rounded-lg border ${
                colorMode === "risk"
                  ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                  : "border-slate-700 text-slate-300"
              }`}
            >
              Risk Band
            </button>
            <button
              onClick={() => setColorMode("after")}
              disabled={!pipeline}
              className={`px-3 py-1.5 rounded-lg border ${
                colorMode === "after"
                  ? "bg-emerald-500/20 border-emerald-400 text-emerald-200"
                  : "border-slate-700 text-slate-300 disabled:opacity-40"
              }`}
            >
              Post-Migration Diff
            </button>
          </div>
        </div>

        {error && (
          <div className="mb-3 p-2 bg-red-950/60 border border-red-800 rounded text-xs text-red-200">
            {error}
          </div>
        )}

        <div
          ref={containerRef}
          className="w-full h-[480px] rounded-lg bg-slate-950 border border-slate-800"
        />

        <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-300">
          <span className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-red-500 inline-block" />
            Red (High Risk / Classical)
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-amber-500 inline-block" />
            Amber (Medium / Exception)
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-emerald-500 inline-block" />
            Green (Low Risk / Hybrid PQC)
          </span>
        </div>
      </div>

      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-4">
        <h3 className="text-base font-semibold text-white">Channel Inspector</h3>
        {selectedEdge ? (
          <div className="space-y-3 text-sm">
            <div className="flex items-center justify-between">
              <span className="font-mono text-cyan-300 font-semibold">
                {selectedEdge.id}
              </span>
              <span
                className={`px-2 py-0.5 rounded text-xs font-semibold uppercase ${
                  selectedEdge.risk?.band === "red"
                    ? "bg-red-500/20 text-red-300"
                    : selectedEdge.risk?.band === "amber"
                    ? "bg-amber-500/20 text-amber-300"
                    : "bg-emerald-500/20 text-emerald-300"
                }`}
              >
                {selectedEdge.risk?.band ?? "unknown"}
              </span>
            </div>

            <div className="text-xs text-slate-300 space-y-1 bg-slate-950 p-3 rounded-lg border border-slate-800">
              <div>
                <span className="text-slate-400">Path:</span>{" "}
                <span className="font-mono">
                  {selectedEdge.source} → {selectedEdge.target}
                </span>
              </div>
              <div>
                <span className="text-slate-400">Current Crypto:</span>{" "}
                {selectedEdge.key_exchange} + {selectedEdge.signature}
              </div>
              <div>
                <span className="text-slate-400">Capability:</span>{" "}
                <span
                  className={
                    selectedEdge.client_capability === "legacy_only"
                      ? "text-amber-300 font-semibold"
                      : "text-emerald-300"
                  }
                >
                  {selectedEdge.client_capability}
                </span>
              </div>
              <div>
                <span className="text-slate-400">Shelf Life (X) / Effort (Y):</span>{" "}
                {selectedEdge.data_shelf_life_years}y / {selectedEdge.migration_effort}
              </div>
              <div>
                <span className="text-slate-400">Prerequisites:</span>{" "}
                {selectedEdge.prerequisites.length > 0
                  ? selectedEdge.prerequisites.join(", ")
                  : "None"}
              </div>
            </div>

            {selectedEdge.risk && (
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="bg-slate-950 p-2.5 rounded border border-slate-800">
                  <div className="text-slate-400">Risk Score</div>
                  <div className="text-lg font-bold text-white">
                    {selectedEdge.risk.risk_score}
                  </div>
                </div>
                <div className="bg-slate-950 p-2.5 rounded border border-slate-800">
                  <div className="text-slate-400">Mosca Gap (X+Y-Z)</div>
                  <div className="text-lg font-bold text-white">
                    {selectedEdge.risk.mosca_gap}y
                  </div>
                </div>
              </div>
            )}

            {blast && (
              <div className="bg-slate-950 p-3 rounded-lg border border-slate-800 space-y-2">
                <div className="flex justify-between text-xs">
                  <span className="text-slate-400">Criticality Blast Radius</span>
                  <span className="font-semibold text-red-300">
                    {(blast.score * 100).toFixed(1)}%
                  </span>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {blast.affected_services.map((svc) => (
                    <span
                      key={svc}
                      className="px-2 py-0.5 rounded bg-red-950/70 border border-red-800/70 text-[11px] font-mono text-red-200"
                    >
                      {svc}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : (
          <p className="text-xs text-slate-400">Select an edge to inspect.</p>
        )}
      </div>
    </div>
  );
}
