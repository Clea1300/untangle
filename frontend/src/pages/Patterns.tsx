import { Grid3x3, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { AssetSelector, JobStatus, NoCollection, useAssets, useJobRunner } from "../components/assets";
import { Button, Card, Field, Notice, PageHeader, Select, Slider, Toggle, inputCls } from "../components/ui";
import { useApp } from "../state";

export default function Patterns() {
  const { collection, meta, toast, refresh } = useApp();
  const src = useAssets(collection?.id ?? null, "cutout,enhanced,sticker");
  const out = useAssets(collection?.id ?? null, "pattern");
  const [sel, setSel] = useState<number[]>([]);
  const [o, setO] = useState({ layout: "half_drop", columns: 4, scale: 0.75, spacing: 0, rotation: 0, rotation_jitter: 0,
    background: "#F5EEDC", transparent: false, seed: 7, alternate_flip: false, size: "3600", format: "PNG", name: "" });
  const [tile, setTile] = useState<{ url: string; seamless: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const runner = useJobRunner(useCallback(() => { out.reload(); refresh(); }, [out, refresh]));
  const timer = useRef<number | undefined>(undefined);

  const body = useCallback(() => ({
    asset_ids: sel, size: Number(o.size), layout: o.layout, columns: o.columns, scale: o.scale, spacing: o.spacing,
    rotation: o.rotation, rotation_jitter: o.rotation_jitter, background: o.transparent ? null : o.background, seed: o.seed,
    alternate_flip: o.alternate_flip, format: o.transparent ? "PNG" : o.format, name: o.name,
  }), [sel, o]);

  const renderPreview = useCallback(async () => {
    if (!sel.length) return;
    setBusy(true);
    try {
      const res = await fetch("/api/studio/patterns/preview", { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-Requested-With": "ClipForge" }, body: JSON.stringify(body()) });
      if (!res.ok) throw new Error((await res.json()).detail);
      const blob = await res.blob();
      setTile((t) => { if (t) URL.revokeObjectURL(t.url); return { url: URL.createObjectURL(blob), seamless: res.headers.get("X-Seamless") === "1" }; });
    } catch (e: any) {
      toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  }, [sel, body, toast]);

  useEffect(() => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(renderPreview, 450);
    return () => window.clearTimeout(timer.current);
  }, [renderPreview]);

  if (!collection) return <NoCollection />;
  return (
    <>
      <PageHeader eyebrow="Creative" title="Seamless Pattern Studio" description="Build repeating tiles from processed clipart. The live preview repeats the tile 3×3 so seams are easy to spot." />
      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <div className="space-y-6">
          <Card title="Live tiled preview" subtitle={tile ? (tile.seamless ? "Edge continuity check: passed (heuristic)" : "Edge continuity check: possible seam — inspect visually") : "Select motifs to preview"}
            actions={<Button variant="ghost" busy={busy} icon={<RefreshCw className="h-4 w-4" />} onClick={renderPreview}>Refresh</Button>}>
            <div className="aspect-[16/9] w-full rounded-xl border border-obsidian-600 checkerboard"
              style={tile ? { backgroundImage: `url(${tile.url})`, backgroundSize: "33.33% auto", backgroundRepeat: "repeat" } : undefined} role="img" aria-label="Tiled pattern preview" />
          </Card>
          <Card title="Motifs"><AssetSelector assets={src.assets} selected={sel} setSelected={setSel} loading={src.loading} emptyText="Patterns are built from transparent cut-outs, enhanced images or stickers." /></Card>
        </div>
        <Card title="Pattern settings">
          <div className="space-y-4">
            <Select label="Repeat" value={o.layout} onChange={(v) => setO({ ...o, layout: v })} options={(meta?.pattern_layouts ?? []).map((l) => ({ value: l, label: { straight: "Straight / grid", half_drop: "Half-drop", brick: "Brick", scatter: "Random scatter", mirror: "Mirrored" }[l] ?? l }))} />
            <Slider label="Motifs per row" min={1} max={12} value={o.columns} onChange={(v) => setO({ ...o, columns: v })} />
            <Slider label="Scale" min={0.2} max={1.5} step={0.05} value={o.scale} onChange={(v) => setO({ ...o, scale: v })} />
            <Slider label="Spacing" min={0} max={600} step={10} value={o.spacing} suffix=" px" onChange={(v) => setO({ ...o, spacing: v })} />
            <Slider label="Rotation" min={-180} max={180} value={o.rotation} suffix="°" onChange={(v) => setO({ ...o, rotation: v })} />
            <Slider label="Random rotation" min={0} max={90} value={o.rotation_jitter} suffix="°" onChange={(v) => setO({ ...o, rotation_jitter: v })} />
            <Toggle label="Mirror alternate motifs" checked={o.alternate_flip} onChange={(v) => setO({ ...o, alternate_flip: v })} />
            <div className="flex items-end gap-3">
              <Field label="Background"><input type="color" value={o.background} disabled={o.transparent} onChange={(e) => setO({ ...o, background: e.target.value })} aria-label="Background colour" /></Field>
              <div className="flex gap-1 pb-1">{(collection.palette ?? []).map((c) => <button key={c} className="h-6 w-6 rounded-full border border-obsidian-500" style={{ background: c }} onClick={() => setO({ ...o, background: c, transparent: false })} aria-label={`Background ${c}`} />)}</div>
            </div>
            <Toggle label="Transparent background (PNG)" checked={o.transparent} onChange={(v) => setO({ ...o, transparent: v })} />
            {o.layout === "scatter" && <Field label="Scatter seed"><input type="number" className={inputCls} value={o.seed} onChange={(e) => setO({ ...o, seed: Number(e.target.value) })} /></Field>}
            <div className="grid grid-cols-2 gap-3">
              <Select label="Export size" value={o.size} onChange={(v) => setO({ ...o, size: v })} options={[{ value: "3600", label: "3600 × 3600" }, { value: "6000", label: "6000 × 6000" }, { value: "2048", label: "2048 × 2048" }]} />
              <Select label="Format" value={o.format} onChange={(v) => setO({ ...o, format: v })} options={["PNG", "JPEG"]} />
            </div>
            {o.size === "6000" && <Notice tone="warn">6000 px tiles need roughly 150–300 MB of RAM while rendering.</Notice>}
            <Field label="Pattern name"><input className={inputCls} value={o.name} placeholder="e.g. gilded toys half-drop" onChange={(e) => setO({ ...o, name: e.target.value })} /></Field>
            <Button variant="gold" className="w-full" icon={<Grid3x3 className="h-4 w-4" />} disabled={!sel.length} busy={runner.busy}
              onClick={() => runner.run("/api/studio/patterns", body(), "Pattern export")}>Export full-size pattern</Button>
            <JobStatus job={runner.job} />
          </div>
        </Card>
      </div>
      <Card className="mt-6" title="Exported patterns">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
          {out.assets.map((a) => (
            <a key={a.id} href={`/api/assets/${a.id}/download`} className="overflow-hidden rounded-xl border border-obsidian-600 hover:border-gold-500">
              <div className="aspect-square" style={{ backgroundImage: `url(${a.thumb_url}?size=256)`, backgroundSize: "50%" }} />
              <p className="truncate px-2 py-1.5 text-xs">{a.name} · {a.width}px · {a.meta.seamless_check?.seamless ? "seamless ✓" : "check seams"}</p>
            </a>
          ))}
        </div>
        {!out.assets.length && <p className="text-sm text-ivory-400">No patterns exported yet.</p>}
      </Card>
    </>
  );
}
