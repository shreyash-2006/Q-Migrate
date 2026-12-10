import { useState } from "react";
import { FileJson, Upload, CheckCircle2, Loader2 } from "lucide-react";
import { api, InventoryPreview, InventoryInput, MigrationStrategy } from "../api";

interface InventoryUploadProps {
  strategy: MigrationStrategy;
  preview: InventoryPreview | null;
  onImport: (input: InventoryInput, data: InventoryPreview) => void;
  running: boolean;
  setImportBusy: (busy: boolean) => void;
  zYears: number;
  budget: number;
}

export default function InventoryUpload({ strategy, preview, onImport, running, setImportBusy, zYears, budget }: InventoryUploadProps) {
  const [cbom, setCbom] = useState<File | null>(null);
  const [topology, setTopology] = useState<File | null>(null);

  const [importError, setImportError] = useState("");
  const [importing, setImporting] = useState(false);
  const importData = async () => {
    if (!cbom || !topology) return;
    setImportError(""); setImporting(true); setImportBusy(true);
    try { const input = {cbom: JSON.parse(await cbom.text()), topology: JSON.parse(await topology.text())}; onImport(input, await api.previewInventory(input.cbom, input.topology, zYears, budget, strategy)); }
    catch (e) { setImportError(String(e)); }
    finally { setImporting(false); setImportBusy(false); }
  };
  return (
      <section className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
        <h3 className="text-slate-100 font-semibold text-sm">Activate custom CBOM</h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {([{title:"Cryptographic inventory", detail:"cbom.json - TLS channels and algorithms", file:cbom, set:setCbom}, {title:"Network topology",detail:"topology.json - services and prerequisites",file:topology,set:setTopology}]).map(item => (
            <label key={item.title} className={`relative flex items-center gap-3 p-4 rounded-xl border cursor-pointer transition focus-within:ring-2 focus-within:ring-cyan-400 ${item.file ? "bg-emerald-950/30 border-emerald-600" : "bg-slate-950 border-dashed border-slate-500 hover:border-cyan-400 hover:bg-slate-800"}`}>
              <input className="absolute inset-0 opacity-0 cursor-pointer w-full h-full" type="file" accept=".json,application/json" disabled={importing || running} aria-label={item.title} onChange={e => {item.set(e.target.files?.[0] ?? null);}}/>
              <span className="p-2 rounded-lg bg-slate-800 text-cyan-300">{item.file ? <CheckCircle2 className="w-5 h-5 text-emerald-400"/> : <FileJson className="w-5 h-5"/>}</span>
              <span className="min-w-0 flex-1"><span className="block font-semibold text-slate-100 text-sm">{item.title}</span><span className="block text-slate-400 truncate">{item.file?.name ?? item.detail}</span></span>
              <span className="text-cyan-300 font-semibold">{item.file ? "Replace" : "Browse"}</span>
            </label>
          ))}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-slate-400">{Number(!!cbom)+Number(!!topology)} of 2 files selected</span>
          <button disabled={!cbom || !topology || importing || running} onClick={importData} className="flex items-center gap-2 bg-cyan-600 hover:bg-cyan-500 px-4 py-2 rounded-lg text-white font-semibold disabled:bg-slate-800 disabled:text-slate-500 disabled:cursor-not-allowed">{importing ? <Loader2 className="w-4 h-4 animate-spin"/> : <Upload className="w-4 h-4"/>}{importing ? "Analyzing..." : "Activate inventory"}</button>
        </div>
        {importError && <p className="text-red-300">{importError}</p>}
        {preview && <p className="text-emerald-300" role="status">Custom inventory active: {preview.nodes.length} services / {preview.edges.length} channels.</p>}
      </section>
  );
}
