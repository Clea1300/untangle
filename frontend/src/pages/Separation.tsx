import {
  Combine, Crop, MousePointer2, Save, ScanSearch, Scissors, SplitSquareHorizontal, SplitSquareVertical, SquarePlus,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as RPE } from "react";
import { useSearchParams } from "react-router-dom";
import { api, type Asset, type Region } from "../api";
import { AssetCard, JobStatus, NoCollection, Thumb, useAssets, useJobRunner } from "../components/assets";
import { Button, Card, Field, Notice, PageHeader, Select, Slider, Toggle, cx, inputCls } from "../components/ui";
import { useApp } from "../state";

type Drag =
  | { kind: "move"; idx: number; ox: number; oy: number; start: Region }
  | { kind: "resize"; idx: number; corner: string; start: Region }
  | { kind: "draw"; x0: number; y0: number }
  | null;

interface RegionsResp { regions: Region[]; width: number; height: number; detection?: Record<string, any> }

export default function Separation() {
  const { collection, meta, toast, refresh } = useApp();
  const [params, setParams] = useSearchParams();
  const { assets: sources, reload: reloadSources } = useAssets(collection?.id ?? null, "source");
  const { assets: illos, reload: reloadIllos } = useAssets(collection?.id ?? null, "illustration");
  const sourceId = Number(params.get("source")) || sources[0]?.id || null;
  const source = sources.find((s) => s.id === sourceId) ?? null;

  const [regions, setRegions] = useState<Region[]>([]);
  const [detection, setDetection] = useState<Record<string, any> | undefined>();
  const [dirty, setDirty] = useState(false);
  const [sel, setSel] = useState<number[]>([]);
  const [mode, setMode] = useState<"select" | "draw">("select");
  const [opts, setOpts] = useState({ method: "auto", sensitivity: 50, merge_gap: "", grid_rows: 3, grid_cols: 3 });
  const [extract, setExtract] = useState({ padding: 16, isolate: true });
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState<Drag>(null);
  const [draft, setDraft] = useState<Region | null>(null);
  const svg = useRef<SVGSVGElement>(null);

  const runner = useJobRunner(useCallback(() => {
    reloadIllos();
    reloadSources();
    refresh();
  }, [reloadIllos, reloadSources, refresh]));

  useEffect(() => {
    if (!source) return;
    setRegions(source.regions ?? []);
    setDetection(source.meta?.detection);
    setSel([]);
    setDirty(false);
  }, [source]);

  const apply = (r: RegionsResp) => {
    setRegions(r.regions);
    if (r.detection) setDetection(r.detection);
    setDirty(false);
  };

  const call = async (fn: () => Promise<RegionsResp>, msg?: string) => {
    setBusy(true);
    try {
      apply(await fn());
      if (msg) toast(msg);
    } catch (e: any) {
      toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  };

  const save = () => source && call(() => api.put<RegionsResp>(`/api/assets/${source.id}/regions`, { regions }), "Regions saved");
  const ensureSaved = async () => {
    if (dirty && source) apply(await api.put<RegionsResp>(`/api/assets/${source.id}/regions`, { regions }));
  };

  const detect = () => source && call(() => api.post<RegionsResp>(`/api/assets/${source.id}/detect`, {
    method: opts.method, sensitivity: opts.sensitivity, merge_gap: opts.merge_gap === "" ? null : Number(opts.merge_gap),
    grid_rows: opts.method === "grid" ? opts.grid_rows : 0, grid_cols: opts.method === "grid" ? opts.grid_cols : 0,
  }), undefined).then(() => setSel([]));

  const split = async (axis: "auto" | "x" | "y") => {
    if (!source || sel.length !== 1) return;
    await ensureSaved();
    await call(() => api.post<RegionsResp>(`/api/assets/${source.id}/regions/split`, { index: sel[0], axis }), "Region split");
    setSel([]);
  };
  const merge = async () => {
    if (!source || sel.length < 2) return;
    await ensureSaved();
    await call(() => api.post<RegionsResp>(`/api/assets/${source.id}/regions/merge`, { indices: sel }), "Regions merged");
    setSel([]);
  };
  const del = () => {
    setRegions(regions.filter((_, i) => !sel.includes(i)));
    setSel([]);
    setDirty(true);
  };
  const wholeImage = () => {
    if (!source) return;
    setRegions([{ x: 0, y: 0, w: source.width, h: source.height, label: source.name, method: "manual" }]);
    setDirty(true);
  };

  const runExtract = async () => {
    if (!source) return;
    try {
      await ensureSaved();
    } catch (e: any) {
      toast(e.message, "error");
      return;
    }
    await runner.run("/api/studio/separate", { asset_ids: [source.id], ...extract }, "Extraction");
  };

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if ((e.key === "Delete" || e.key === "Backspace") && sel.length && !(e.target instanceof HTMLInputElement)) del();
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  });

  // --------------------------------------------------------- pointer logic
  const pt = (e: RPE) => {
    const s = svg.current!;
    const p = s.createSVGPoint();
    p.x = e.clientX;
    p.y = e.clientY;
    const r = p.matrixTransform(s.getScreenCTM()!.inverse());
    return { x: Math.round(r.x), y: Math.round(r.y) };
  };
  const clampR = (r: Region): Region => {
    if (!source) return r;
    const x = Math.max(0, Math.min(r.x, source.width - 2));
    const y = Math.max(0, Math.min(r.y, source.height - 2));
    return { ...r, x, y, w: Math.max(2, Math.min(r.w, source.width - x)), h: Math.max(2, Math.min(r.h, source.height - y)) };
  };
  const onDown = (e: RPE, idx?: number, corner?: string) => {
    e.stopPropagation();
    (e.target as Element).setPointerCapture?.(e.pointerId);
    const p = pt(e);
    if (mode === "draw" && idx === undefined) {
      setDrag({ kind: "draw", x0: p.x, y0: p.y });
      return;
    }
    if (idx === undefined) {
      setSel([]);
      return;
    }
    setSel(e.shiftKey ? (sel.includes(idx) ? sel.filter((i) => i !== idx) : [...sel, idx]) : [idx]);
    if (corner) setDrag({ kind: "resize", idx, corner, start: regions[idx] });
    else setDrag({ kind: "move", idx, ox: p.x, oy: p.y, start: regions[idx] });
  };
  const onMove = (e: RPE) => {
    if (!drag) return;
    const p = pt(e);
    if (drag.kind === "draw") {
      setDraft({ x: Math.min(p.x, drag.x0), y: Math.min(p.y, drag.y0), w: Math.abs(p.x - drag.x0), h: Math.abs(p.y - drag.y0), label: "" });
      return;
    }
    const s = drag.start;
    let r: Region = { ...s };
    if (drag.kind === "move") r = { ...s, x: s.x + p.x - drag.ox, y: s.y + p.y - drag.oy };
    else {
      const x2 = s.x + s.w, y2 = s.y + s.h;
      const nx = drag.corner.includes("w") ? Math.min(p.x, x2 - 4) : s.x;
      const ny = drag.corner.includes("n") ? Math.min(p.y, y2 - 4) : s.y;
      const nx2 = drag.corner.includes("e") ? Math.max(p.x, s.x + 4) : x2;
      const ny2 = drag.corner.includes("s") ? Math.max(p.y, s.y + 4) : y2;
      r = { ...s, x: nx, y: ny, w: nx2 - nx, h: ny2 - ny };
    }
    setRegions(regions.map((x, i) => (i === drag.idx ? clampR(r) : x)));
    setDirty(true);
  };
  const onUp = () => {
    if (drag?.kind === "draw" && draft && draft.w > 6 && draft.h > 6) {
      setRegions([...regions, { ...clampR(draft), method: "manual" }]);
      setSel([regions.length]);
      setDirty(true);
    }
    setDraft(null);
    setDrag(null);
  };

  const stroke = useMemo(() => (source ? Math.max(2, Math.round(Math.max(source.width, source.height) / 400)) : 2), [source]);
  const handle = stroke * 5;

  if (!collection) return <NoCollection />;

  return (
    <>
      <PageHeader eyebrow="Step 2 · 3" title="Intelligent Clipart Separation"
        description="Detect every illustration on a generated sheet, correct the boxes by hand, then extract each one as its own file. Nothing assumes even spacing — fix anything the detector misses." />
      {!sources.length && <Notice>Upload a clipart sheet in the Import Studio first.</Notice>}
      {sources.length > 0 && (
        <div className="grid gap-6 xl:grid-cols-[220px_1fr_320px]">
          <Card title="Sources" className="xl:max-h-[78vh] xl:overflow-y-auto">
            <div className="grid grid-cols-3 gap-2 xl:grid-cols-1">
              {sources.map((s) => (
                <button key={s.id} onClick={() => setParams({ source: String(s.id) })}
                  className={cx("overflow-hidden rounded-lg border text-left", s.id === sourceId ? "border-gold-500" : "border-obsidian-600")}>
                  <Thumb asset={s} className="aspect-[4/3] w-full bg-obsidian-700" size={256} />
                  <p className="truncate px-2 py-1 text-xs">{s.name}</p>
                </button>
              ))}
            </div>
          </Card>

          <Card title={source ? `${source.name} · ${source.width}×${source.height}` : "Select a source"}
            subtitle={`${regions.length} region(s)${dirty ? " · unsaved changes" : ""}${detection?.strategy ? ` · detected with ${detection.strategy}` : ""}`}
            actions={<>
              <Button variant={mode === "select" ? "subtle" : "ghost"} icon={<MousePointer2 className="h-4 w-4" />} onClick={() => setMode("select")} aria-pressed={mode === "select"}>Select</Button>
              <Button variant={mode === "draw" ? "subtle" : "ghost"} icon={<SquarePlus className="h-4 w-4" />} onClick={() => setMode("draw")} aria-pressed={mode === "draw"}>Add region</Button>
              <Button variant="gold" icon={<Save className="h-4 w-4" />} disabled={!dirty} busy={busy} onClick={save}>Save</Button>
            </>}>
            {source && (
              <div className="checkerboard-dark overflow-hidden rounded-xl">
                <svg ref={svg} viewBox={`0 0 ${source.width} ${source.height}`} className={cx("block h-auto max-h-[70vh] w-full touch-none select-none", mode === "draw" ? "cursor-crosshair" : "cursor-default")}
                  onPointerDown={(e) => onDown(e)} onPointerMove={onMove} onPointerUp={onUp} role="img" aria-label="Detection regions editor">
                  <image href={`${source.thumb_url}?size=1024`} x={0} y={0} width={source.width} height={source.height} preserveAspectRatio="none" />
                  {regions.map((r, i) => {
                    const on = sel.includes(i);
                    return (
                      <g key={i}>
                        <rect x={r.x} y={r.y} width={r.w} height={r.h} fill={on ? "rgba(201,162,74,0.18)" : "rgba(109,75,176,0.10)"}
                          stroke={on ? "#e3c77e" : "#9b80d4"} strokeWidth={stroke} className="cursor-move"
                          onPointerDown={(e) => onDown(e, i)} />
                        <text x={r.x + stroke * 3} y={r.y + stroke * 12} fontSize={stroke * 10} fill="#f1dfae" stroke="#0b0a0f" strokeWidth={stroke / 2} paintOrder="stroke">
                          {i + 1}{r.label ? ` · ${r.label}` : ""}
                        </text>
                        {on && ["nw", "ne", "sw", "se"].map((c) => (
                          <rect key={c} x={(c.includes("w") ? r.x : r.x + r.w) - handle / 2} y={(c.includes("n") ? r.y : r.y + r.h) - handle / 2}
                            width={handle} height={handle} fill="#c9a24a" stroke="#0b0a0f" strokeWidth={stroke / 2}
                            className={c === "nw" || c === "se" ? "cursor-nwse-resize" : "cursor-nesw-resize"} onPointerDown={(e) => onDown(e, i, c)} />
                        ))}
                      </g>
                    );
                  })}
                  {draft && <rect x={draft.x} y={draft.y} width={draft.w} height={draft.h} fill="rgba(201,162,74,0.15)" stroke="#e3c77e" strokeDasharray={`${stroke * 4}`} strokeWidth={stroke} />}
                </svg>
              </div>
            )}
            <p className="mt-2 text-xs text-ivory-500">Click a box to select (Shift-click for several). Drag to move, drag gold corners to resize, Delete to remove. Use “Add region” and drag to draw a missing illustration.</p>
            {sel.length === 1 && regions[sel[0]] && (
              <div className="mt-3 grid gap-3 sm:grid-cols-[1fr_auto]">
                <Field label={`Name for region ${sel[0] + 1} (used in file names)`}>
                  <input className={inputCls} value={regions[sel[0]].label} placeholder="e.g. rocking horse"
                    onChange={(e) => { setRegions(regions.map((r, i) => (i === sel[0] ? { ...r, label: e.target.value } : r))); setDirty(true); }} />
                </Field>
              </div>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              <Button disabled={sel.length !== 1} busy={busy} icon={<Scissors className="h-4 w-4" />} onClick={() => split("auto")}>Auto split</Button>
              <Button disabled={sel.length !== 1} icon={<SplitSquareHorizontal className="h-4 w-4" />} onClick={() => split("x")}>Split vertical</Button>
              <Button disabled={sel.length !== 1} icon={<SplitSquareVertical className="h-4 w-4" />} onClick={() => split("y")}>Split horizontal</Button>
              <Button disabled={sel.length < 2} icon={<Combine className="h-4 w-4" />} onClick={merge}>Merge selected</Button>
              <Button variant="danger" disabled={!sel.length} icon={<Trash2 className="h-4 w-4" />} onClick={del}>Delete</Button>
              <Button variant="ghost" onClick={wholeImage}>Use whole image as one illustration</Button>
            </div>
          </Card>

          <div className="space-y-6">
            <Card title="Automatic detection">
              <div className="space-y-4">
                <Select label="Method" value={opts.method} onChange={(v) => setOpts({ ...opts, method: v })}
                  options={(meta?.separation_methods ?? ["auto"]).map((m) => ({ value: m, label: {
                    auto: "Auto (recommended)", contour: "Contour detection", components: "Connected components",
                    edges: "Edge analysis (busy backgrounds)", grid: "Grid extraction" }[m] ?? m }))} />
                <Slider label="Sensitivity" min={0} max={100} value={opts.sensitivity} onChange={(v) => setOpts({ ...opts, sensitivity: v })}
                  hint="Higher finds fainter and smaller objects (and more noise)." />
                <Field label="Merge gap (px)" hint="Joins nearby fragments of one illustration. Blank = automatic.">
                  <input className={inputCls} type="number" min={0} value={opts.merge_gap} onChange={(e) => setOpts({ ...opts, merge_gap: e.target.value })} />
                </Field>
                {opts.method === "grid" && (
                  <div className="grid grid-cols-2 gap-3">
                    <Field label="Rows"><input className={inputCls} type="number" min={1} max={50} value={opts.grid_rows} onChange={(e) => setOpts({ ...opts, grid_rows: Number(e.target.value) })} /></Field>
                    <Field label="Columns"><input className={inputCls} type="number" min={1} max={50} value={opts.grid_cols} onChange={(e) => setOpts({ ...opts, grid_cols: Number(e.target.value) })} /></Field>
                  </div>
                )}
                <Button variant="subtle" className="w-full" busy={busy} icon={<ScanSearch className="h-4 w-4" />} onClick={detect} disabled={!source}>Detect illustrations</Button>
              </div>
            </Card>
            <Card title="Extract">
              <div className="space-y-4">
                <Slider label="Padding" min={0} max={200} value={extract.padding} suffix=" px" onChange={(v) => setExtract({ ...extract, padding: v })} />
                <Toggle label="Isolate from neighbours" checked={extract.isolate} onChange={(v) => setExtract({ ...extract, isolate: v })}
                  hint="On transparent sheets, hides parts of other illustrations that fall inside the padding." />
                <Button variant="gold" className="w-full" busy={runner.busy} disabled={!regions.length} icon={<Crop className="h-4 w-4" />} onClick={runExtract}>
                  Extract {regions.length} illustration(s)
                </Button>
                <JobStatus job={runner.job} />
              </div>
            </Card>
          </div>
        </div>
      )}
      {illos.length > 0 && (
        <Card className="mt-6" title="Extracted illustrations" subtitle={`${illos.length} in this collection · rename them before packaging`}>
          <IllustrationGrid illos={illos} onChanged={reloadIllos} />
        </Card>
      )}
    </>
  );
}

function IllustrationGrid({ illos, onChanged }: { illos: Asset[]; onChanged: () => void }) {
  const { toast } = useApp();
  const rename = async (a: Asset) => {
    const name = window.prompt("Illustration name (used in file names)", a.name);
    if (name === null) return;
    await api.patch(`/api/assets/${a.id}`, { name }).then(onChanged).catch((e) => toast(e.message, "error"));
  };
  const remove = async (a: Asset) => {
    if (!window.confirm(`Delete ${a.name}?`)) return;
    await api.del(`/api/assets/${a.id}`).then(onChanged).catch((e) => toast(e.message, "error"));
  };
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-6">
      {illos.map((a) => (
        <div key={a.id} className="space-y-1">
          <AssetCard a={a} onOpen={() => rename(a)} />
          <div className="flex justify-between text-xs">
            <button className="text-ivory-400 hover:text-gold-300" onClick={() => rename(a)}>Rename</button>
            <button className="text-ivory-500 hover:text-ruby-400" onClick={() => remove(a)}>Delete</button>
          </div>
        </div>
      ))}
    </div>
  );
}
