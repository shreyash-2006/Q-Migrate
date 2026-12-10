import { useEffect, useRef, useState } from "react";
import cytoscape, { Core } from "cytoscape";
import {
  api,
  BlastResponse,
  ChannelEdge,
  GraphResponse, InventoryPreview,
  PipelineResponse,
} from "../api";

interface GraphViewProps {
  preview: InventoryPreview | null;
  zYears: number;
  pipeline: PipelineResponse | null;
}

// Stable left-to-right architecture: channels follow caller -> dependency.
const BANK_POSITIONS: Record<string, {x:number;y:number}> = {
  svc_portal:{x:85,y:95}, svc_mobile:{x:85,y:270},
  svc_gateway:{x:285,y:95}, svc_switch:{x:485,y:270},
  svc_core:{x:690,y:95}, svc_hsm:{x:890,y:95},
  svc_card:{x:690,y:230}, svc_fraud:{x:690,y:365},
  svc_notify:{x:890,y:365}, svc_partner:{x:690,y:500},
};
const SHORT_NAMES: Record<string,string> = {
  svc_mobile:"Mobile / UPI",svc_core:"Core Banking",svc_partner:"Partner Bank",svc_notify:"Notifications",
};
const BAND_COLOR: Record<string, string> = {
  red: "#b94a40",
  amber: "#b77b25",
  green: "#437d54",
};

export default function GraphView({ zYears, pipeline, preview }: GraphViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);

  const [graph, setGraph] = useState<GraphResponse | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<ChannelEdge | null>(null);
  const [blast, setBlast] = useState<BlastResponse | null>(null);
  const [colorMode, setColorMode] = useState<"risk" | "after">("risk");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (preview ? Promise.resolve(preview) : api.getGraph(zYears))
      .then((data) => {
        if (!active) return;
        setGraph(data);
        setSelectedEdge(previous => data.edges.find(e => e.id === previous?.id) ?? data.edges.find(e => e.id === "ch_04") ?? data.edges[0] ?? null);
      })
      .catch((err) => active && setError(String(err)));
    return () => {
      active = false;
    };
  }, [zYears, preview]);

  useEffect(() => {
    if (!selectedEdge) return;
    setBlast(null);
    let active = true;
    (preview ? Promise.resolve(preview.blast[selectedEdge.id]) : api.getBlast(selectedEdge.id))
      .then((b) => active && setBlast(b))
      .catch((err) => active && setError(String(err)));
    return () => {
      active = false;
    };
  }, [selectedEdge?.id, preview]);

  useEffect(() => {
    if (!containerRef.current || !graph) return;

    const diffColorById = new Map<string, string>();
    if (pipeline?.diff?.edges) {
      for (const e of pipeline.diff.edges) {
        diffColorById.set(e.channel_id, BAND_COLOR[e.color] ?? "#83725f");
      }
    }

    const elements = [
      ...graph.nodes.map((n) => ({
        position: BANK_POSITIONS[n.id],
        data: {
          id: n.id,
          label: `${SHORT_NAMES[n.id] ?? n.name}\nCriticality ${n.criticality}/10`,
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
            label: e.id,
            color,
          },
        };
      }),
    ];

    cyRef.current?.destroy();
    const cy = cytoscape({
      container: containerRef.current,
      elements,
      layout: { name: preview ? "breadthfirst" : "preset", padding: 32 },
      minZoom: 0.25, maxZoom: 2.5,
      style: [
        {
          selector: "node",
          style: {
            "background-color": "#fffefa",
            "border-color": "#b5a48e",
            "border-width": 2,
            color: "#29251f",
            label: "data(label)",
            "font-size": 13,
            "text-max-width": "145px",
            "text-wrap": "wrap",
            "text-valign": "center",
            "text-halign": "center",
            width: 148,
            height: 62,
            shape: "round-rectangle",
          },
        },
        {
          selector: 'node[realContainer = "yes"]',
          style: {
            "border-color": "#99754e",
            "border-width": 3,
            "background-color": "#f1e7d8",
          },
        },
        {
          selector: "node.affected",
          style: {
            "background-color": "#f5d6ce",
            "border-color": "#bd685a",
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
            "line-opacity": 0.9,
            label: "data(label)",
            "font-size": 12,
            "arrow-scale": 1.2,
            color: "#51483d",
            "text-background-color": "#f5f1e9",
            "text-background-opacity": 0.85,
            "text-background-padding": "2px",
          },
        },
        {
          selector: "edge:selected, edge.inspected",
          style: {
            width: 5,
            "text-background-color": "#dfd0b9",
            "text-background-opacity": 1,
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
  }, [graph, colorMode, pipeline, preview]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes().removeClass("affected");
    if (blast?.channel_id === selectedEdge?.id && blast?.affected_services) {
      for (const sid of blast.affected_services) {
        cy.getElementById(sid).addClass("affected");
      }
    }
    cy.edges().removeClass("inspected");
    if (selectedEdge) cy.getElementById(selectedEdge.id).addClass("inspected");
  }, [blast, graph, colorMode, pipeline, selectedEdge]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
      <div className="lg:col-span-2 bg-slate-900 border border-slate-800 rounded-xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h2 className="text-lg font-semibold text-slate-100">
              Bank Dependency Graph ({graph?.nodes.length ?? 0} services · {graph?.edges.length ?? 0} TLS channels)
            </h2>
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

        <div className="flex flex-wrap items-center gap-2 mb-2 text-xs text-slate-400">
          <button className="ml-auto px-3 py-1 rounded border border-slate-600 hover:bg-slate-700" onClick={() => cyRef.current?.fit(cyRef.current.elements(),32)}>Fit graph</button>
        </div>
        <div
          ref={containerRef}
          className="w-full h-[560px] rounded-lg bg-slate-950 border border-slate-800"
        />

        <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-300">
          <span className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-red-500 inline-block" />
            {colorMode === "risk" ? "High risk (≥60)" : "Classical / not migrated"}
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-amber-500 inline-block" />
            {colorMode === "risk" ? "Medium risk (30–59)" : "Legacy exception"}
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-emerald-500 inline-block" />
            {colorMode === "risk" ? "Low risk (<30)" : "Hybrid migration"}
          </span>
          <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded bg-red-900 border border-red-400"/> Affected service (selected channel)</span>
        </div>
      </div>

      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-4">
        <h3 className="text-base font-semibold text-slate-100">Channel Inspector</h3>
        <label className="block text-xs text-slate-400">Inspect channel
          <select value={selectedEdge?.id ?? ""} onChange={e => setSelectedEdge(graph?.edges.find(x => x.id === e.target.value) ?? null)} className="block w-full mt-1 rounded-lg border border-slate-600 bg-slate-950 p-2 text-slate-100">
            {graph?.edges.map(e => <option key={e.id} value={e.id}>{e.id}: {SHORT_NAMES[e.source] ?? graph.nodes.find(n=>n.id===e.source)?.name} → {SHORT_NAMES[e.target] ?? graph.nodes.find(n=>n.id===e.target)?.name}</option>)}
          </select>
        </label>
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
                  <div className="text-lg font-bold text-slate-100">
                    {selectedEdge.risk.risk_score}
                  </div>
                </div>
                <div className="bg-slate-950 p-2.5 rounded border border-slate-800">
                  <div className="text-slate-400">Mosca Gap (X+Y-Z)</div>
                  <div className="text-lg font-bold text-slate-100">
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
