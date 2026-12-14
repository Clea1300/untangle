import { Brush, Check, Eraser, Eye, RotateCcw, Sparkles, Undo2, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type PointerEvent as RPE } from "react";
import { api, type Asset } from "../api";
import { AssetSelector, JobStatus, NoCollection, ResolutionLabel, useAssets, useJobRunner } from "../components/assets";
import { Button, Card, Modal, Notice, PageHeader, Select, Slider, Toggle, cx } from "../components/ui";
import { useApp } from "../state";

type Opts = {
  method: string; tolerance: number; softness: number; contiguous: boolean; alpha_matting: boolean; model: string;
  shift: number; feather: number; spill: number; min_island: number; smooth: number; color: string;
};

const DEFAULTS: Opts = { method: "auto", tolerance: 20, softness: 12, contiguous: true, alpha_matting: false, model: "",
  shift: 0, feather: 0, spill: 0, min_island: 0, smooth: 0, color: "" };

function hexToRgb(h: string) {
  const m = /^#?([0-9a-f]{6})$/i.exec(h);
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function body(o: Opts) {
  return {
    method: o.method, tolerance: o.tolerance, softness: o.softness, contiguous: o.contiguous,
    alpha_matting: o.alpha_matting, model: o.model || null, shift: o.shift, feather: o.feather, spill: o.spill,
    min_island: o.min_island, smooth: o.smooth, color: o.color ? hexToRgb(o.color) : null,
  };
}

export function BeforeAfter({ before, after, bg }: { before: string; after: string; bg: string }) {
  const [pos, setPos] = useState(50);
  return (
    <div className="space-y-2">
      <div className={cx("relative aspect-square w-full overflow-hidden rounded-xl", bg)} style={bg.startsWith("#") ? { background: bg } : undefined}>
        <img src={after} alt="After background removal" className="absolute inset-0 h-full w-full object-contain" />
        <div className="absolute inset-0 overflow-hidden" style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }}>
          <img src={before} alt="Before" className="absolute inset-0 h-full w-full object-contain" />
        </div>
        <div className="pointer-events-none absolute inset-y-0 w-0.5 bg-gold-300 shadow-[0_0_10px_#c9a24a]" style={{ left: `${pos}%` }} />
        <span className="absolute left-2 top-2 rounded bg-obsidian-900/80 px-2 py-0.5 text-[11px]">Before</span>
        <span className="absolute right-2 top-2 rounded bg-obsidian-900/80 px-2 py-0.5 text-[11px]">After</span>
      </div>
      <input type="range" min={0} max={100} value={pos} onChange={(e) => setPos(Number(e.target.value))} className="w-full" aria-label="Before/after comparison" />
    </div>
  );
}

const BACKDROPS = [
  { label: "Checker", cls: "checkerboard" }, { label: "Dark", cls: "checkerboard-dark" },
  { label: "Black", cls: "#000000" }, { label: "White", cls: "#ffffff" }, { label: "Burgundy", cls: "#7A1F2B" }, { label: "Emerald", cls: "#1F5135" },
];

interface Stroke { mode: "erase" | "restore"; radius: number; hardness: number; points: number[][] }

function BrushEditor({ asset, onSaved }: { asset: Asset; onSaved: () => void }) {
  const { toast } = useApp();
  const canvas = useRef<HTMLCanvasElement>(null);
  const [mode, setMode] = useState<"erase" | "restore">("erase");
  const [radius, setRadius] = useState(Math.max(4, Math.round(Math.max(asset.width, asset.height) / 60)));
  const [hardness, setHardness] = useState(0.8);
  const [strokes, setStrokes] = useState<Stroke[]>([]);
  const [busy, setBusy] = useState(false);
  const drawing = useRef<Stroke | null>(null);

  const redraw = useCallback(() => {
    const c = canvas.current;
    if (!c) return;
    const ctx = c.getContext("2d")!;
    ctx.clearRect(0, 0, c.width, c.height);
    for (const s of [...strokes, ...(drawing.current ? [drawing.current] : [])]) {
      ctx.strokeStyle = s.mode === "erase" ? "rgba(226,104,122,0.55)" : "rgba(111,207,159,0.55)";
      ctx.fillStyle = ctx.strokeStyle;
      ctx.lineWidth = s.radius * 2;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.beginPath();
      s.points.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
      if (s.points.length === 1) ctx.arc(s.points[0][0], s.points[0][1], s.radius, 0, Math.PI * 2);
      if (s.points.length === 1) ctx.fill();
      else ctx.stroke();
    }
  }, [strokes]);
  useEffect(redraw, [redraw]);

  const toImg = (e: RPE) => {
    const c = canvas.current!;
    const r = c.getBoundingClientRect();
    return [((e.clientX - r.left) / r.width) * asset.width, ((e.clientY - r.top) / r.height) * asset.height];
  };

  const apply = async () => {
    setBusy(true);
    try {
      await api.post(`/api/assets/${asset.id}/brush`, { strokes });
      toast(`Applied ${strokes.length} brush stroke(s)`);
      setStrokes([]);
      onSaved();
    } catch (e: any) {
      toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant={mode === "erase" ? "subtle" : "ghost"} icon={<Eraser className="h-4 w-4" />} onClick={() => setMode("erase")} aria-pressed={mode === "erase"}>Erase</Button>
        <Button variant={mode === "restore" ? "subtle" : "ghost"} icon={<Brush className="h-4 w-4" />} onClick={() => setMode("restore")} aria-pressed={mode === "restore"}>Restore</Button>
        <Button variant="ghost" icon={<Undo2 className="h-4 w-4" />} disabled={!strokes.length} onClick={() => setStrokes(strokes.slice(0, -1))}>Undo</Button>
        <Button variant="gold" busy={busy} disabled={!strokes.length} onClick={apply}>Apply {strokes.length || ""} stroke(s)</Button>
      </div>
      <div className="grid grid-cols-2 gap-4">
        <Slider label="Brush radius" min={1} max={Math.max(50, Math.round(Math.max(asset.width, asset.height) / 8))} value={radius} onChange={setRadius} suffix=" px" />
        <Slider label="Hardness" min={0} max={1} step={0.05} value={hardness} onChange={setHardness} />
      </div>
      <div className="checkerboard relative mx-auto w-full overflow-hidden rounded-xl" style={{ aspectRatio: `${asset.width}/${asset.height}`, maxHeight: "60vh" }}>
        <img src={`${asset.file_url}?v=${asset.sha256.slice(0, 8)}`} alt="Cut-out being edited" className="absolute inset-0 h-full w-full object-contain" />
        <canvas ref={canvas} width={asset.width} height={asset.height} className="absolute inset-0 h-full w-full cursor-crosshair touch-none"
          onPointerDown={(e) => { (e.target as Element).setPointerCapture(e.pointerId); drawing.current = { mode, radius, hardness, points: [toImg(e)] }; redraw(); }}
          onPointerMove={(e) => { if (drawing.current) { drawing.current.points.push(toImg(e)); redraw(); } }}
          onPointerUp={() => { if (drawing.current) { const s = drawing.current; drawing.current = null; setStrokes((x) => [...x, s]); } }} />
      </div>
      <p className="text-xs text-ivory-500">Red = erase to transparent. Green = restore original pixels from the illustration this cut-out came from.</p>
    </div>
  );
}

export default function Background() {
  const { collection, meta, toast, refresh } = useApp();
  const src = useAssets(collection?.id ?? null, "illustration");
  const cut = useAssets(collection?.id ?? null, "cutout");
  const [selected, setSelected] = useState<number[]>([]);
  const [cutSel, setCutSel] = useState<number[]>([]);
  const [o, setO] = useState<Opts>(DEFAULTS);
  const [preview, setPreview] = useState<string | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [open, setOpen] = useState<Asset | null>(null);
  const [backdrop, setBackdrop] = useState("checkerboard");
  const [tab, setTab] = useState<"compare" | "brush">("compare");
  const onDone = useCallback(() => { cut.reload(); refresh(); }, [cut, refresh]);
  const runner = useJobRunner(onDone);
  const refineRunner = useJobRunner(onDone);

  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);

  const doPreview = async () => {
    if (!selected.length) return;
    setPreviewBusy(true);
    try {
      const blob = await api.blob("/api/studio/remove-background/preview", { asset_ids: [selected[0]], ...body(o) });
      setPreview(URL.createObjectURL(blob));
    } catch (e: any) {
      toast(e.message, "error");
    } finally {
      setPreviewBusy(false);
    }
  };

  const review = async (a: Asset, decision: string) => {
    try {
      await api.post(`/api/assets/${a.id}/review`, { decision });
      toast(`Marked ${decision}`);
      cut.reload();
      setOpen(null);
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  if (!collection) return <NoCollection />;
  const parentOf = (a: Asset) => src.assets.find((s) => s.id === a.parent_id);

  return (
    <>
      <PageHeader eyebrow="Step 4 · 5" title="Background Removal Studio"
        description="AI removal (RemBG, runs on CPU) for complex artwork, colour-key removal for flat backgrounds, then refine edges and touch up with erase/restore brushes." />
      {!meta?.ai_background_available && <div className="mb-4"><Notice tone="warn">AI background removal is unavailable on this server; solid-colour removal still works.</Notice></div>}
      <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
        <Card title="Illustrations" subtitle="Select the illustrations to process">
          <AssetSelector assets={src.assets} selected={selected} setSelected={setSelected} loading={src.loading}
            emptyText="Extract illustrations in the Separation studio first." />
        </Card>
        <div className="space-y-6">
          <Card title="Removal settings">
            <div className="space-y-4">
              <Select label="Method" value={o.method} onChange={(v) => setO({ ...o, method: v })} options={[
                { value: "auto", label: "Auto — choose per image" }, { value: "ai", label: `AI (RemBG · ${meta?.rembg_model ?? "u2net"})` },
                { value: "solid", label: "Solid colour key" }, { value: "keep", label: "Keep existing transparency" }]} />
              {o.method === "ai" && (
                <>
                  <Select label="AI model" value={o.model} onChange={(v) => setO({ ...o, model: v })} options={[
                    { value: "", label: "Server default" }, { value: "u2netp", label: "u2netp — fast, light" },
                    { value: "u2net", label: "u2net — balanced" }, { value: "isnet-general-use", label: "isnet — finest detail, slower" }]} />
                  <Toggle label="Alpha matting" checked={o.alpha_matting} onChange={(v) => setO({ ...o, alpha_matting: v })}
                    hint="Better hair, fur, lace and leaf edges. Slower and uses more memory." />
                </>
              )}
              {(o.method === "solid" || o.method === "auto") && (
                <>
                  <Slider label="Colour tolerance" min={0} max={80} value={o.tolerance} onChange={(v) => setO({ ...o, tolerance: v })} />
                  <Slider label="Edge softness" min={0} max={40} value={o.softness} onChange={(v) => setO({ ...o, softness: v })} />
                  <Toggle label="Only remove colour connected to the edges" checked={o.contiguous} onChange={(v) => setO({ ...o, contiguous: v })}
                    hint="Protects interior details of the same colour (e.g. white lace)." />
                  <label className="flex items-center gap-2 text-sm">
                    <input type="color" value={o.color || "#ffffff"} onChange={(e) => setO({ ...o, color: e.target.value })} aria-label="Background colour" />
                    <span>{o.color ? `Background colour ${o.color}` : "Auto-detect background colour"}</span>
                    {o.color && <button className="text-xs text-ivory-500" onClick={() => setO({ ...o, color: "" })}>reset</button>}
                  </label>
                </>
              )}
              <p className="pt-2 text-xs font-semibold uppercase tracking-widest text-gold-500">Edge refinement</p>
              <Slider label="Choke / expand" min={-10} max={10} value={o.shift} suffix=" px" onChange={(v) => setO({ ...o, shift: v })} />
              <Slider label="Feather" min={0} max={10} step={0.5} value={o.feather} suffix=" px" onChange={(v) => setO({ ...o, feather: v })} />
              <Slider label="Colour spill reduction" min={0} max={1} step={0.05} value={o.spill} onChange={(v) => setO({ ...o, spill: v })} />
              <Slider label="Remove specks smaller than" min={0} max={2000} step={10} value={o.min_island} suffix=" px²" onChange={(v) => setO({ ...o, min_island: v })} />
              <div className="flex flex-wrap gap-2">
                <Button icon={<Eye className="h-4 w-4" />} busy={previewBusy} disabled={!selected.length} onClick={doPreview}>Preview first</Button>
                <Button variant="gold" icon={<Sparkles className="h-4 w-4" />} busy={runner.busy} disabled={!selected.length}
                  onClick={() => runner.run("/api/studio/remove-background", { asset_ids: selected, ...body(o) }, "Background removal")}>
                  Process {selected.length}
                </Button>
                <Button variant="ghost" icon={<RotateCcw className="h-4 w-4" />} onClick={() => setO(DEFAULTS)}>Reset</Button>
              </div>
              <JobStatus job={runner.job} />
              {preview && <div className="checkerboard overflow-hidden rounded-xl"><img src={preview} alt="Preview" className="w-full" /></div>}
            </div>
          </Card>
        </div>
      </div>

      <Card className="mt-6" title="Cut-outs" subtitle="Click to compare, brush-edit, approve or reject. Select several to re-refine together."
        actions={<Button busy={refineRunner.busy} disabled={!cutSel.length}
          onClick={() => refineRunner.run("/api/studio/refine", { asset_ids: cutSel, shift: o.shift, feather: o.feather, spill: o.spill, min_island: o.min_island, smooth: o.smooth }, "Edge refinement")}>
          Re-refine {cutSel.length} with current edge settings</Button>}>
        <JobStatus job={refineRunner.job} />
        <div className="mt-2">
          <AssetSelector assets={cut.assets} selected={cutSel} setSelected={setCutSel} onOpen={setOpen} loading={cut.loading}
            emptyText="Processed cut-outs will appear here." />
        </div>
      </Card>

      <Modal open={!!open} onClose={() => setOpen(null)} title={open ? `Cut-out · ${open.name}` : ""} wide>
        {open && (
          <div className="grid gap-6 lg:grid-cols-[1fr_260px]">
            <div>
              <div className="mb-3 flex gap-2">
                <Button variant={tab === "compare" ? "subtle" : "ghost"} onClick={() => setTab("compare")}>Before / after</Button>
                <Button variant={tab === "brush" ? "subtle" : "ghost"} onClick={() => setTab("brush")}>Erase &amp; restore brush</Button>
              </div>
              {tab === "compare" ? (
                <BeforeAfter before={`${parentOf(open)?.thumb_url ?? open.thumb_url}?size=1024`} after={`${open.thumb_url}?size=1024&v=${open.sha256.slice(0, 8)}`} bg={backdrop} />
              ) : (
                <BrushEditor asset={open} onSaved={async () => { await cut.reload(); const fresh = await api.get<Asset>(`/api/assets/${open.id}`); setOpen(fresh); }} />
              )}
            </div>
            <div className="space-y-4 text-sm">
              <div>
                <p className="mb-2 text-xs uppercase tracking-widest text-ivory-400">Preview backdrop</p>
                <div className="flex flex-wrap gap-1.5">
                  {BACKDROPS.map((b) => (
                    <button key={b.label} onClick={() => setBackdrop(b.cls)} className={cx("rounded-md border px-2 py-1 text-xs", backdrop === b.cls ? "border-gold-500 text-gold-200" : "border-obsidian-500")}>{b.label}</button>
                  ))}
                </div>
              </div>
              <dl className="space-y-1 text-xs">
                <div className="flex justify-between"><dt className="text-ivory-400">Size</dt><dd><ResolutionLabel a={open} /></dd></div>
                <div className="flex justify-between"><dt className="text-ivory-400">Method</dt><dd>{open.meta.background?.method}</dd></div>
                <div className="flex justify-between"><dt className="text-ivory-400">Transparent area</dt><dd>{Math.round(open.transparent_ratio * 100)}%</dd></div>
                <div className="flex justify-between"><dt className="text-ivory-400">Brush edits</dt><dd>{open.meta.brush_edits ?? 0}</dd></div>
              </dl>
              <div className="flex flex-col gap-2">
                <Button variant="gold" icon={<Check className="h-4 w-4" />} onClick={() => review(open, "approve")}>Approve</Button>
                <Button variant="danger" icon={<X className="h-4 w-4" />} onClick={() => review(open, "reject")}>Reject</Button>
                <a className="text-center text-xs text-gold-300 underline" href={`${open.file_url}?download=true`}>Download PNG</a>
              </div>
            </div>
          </div>
        )}
      </Modal>
    </>
  );
}
