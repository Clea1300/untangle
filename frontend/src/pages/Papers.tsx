import { ScrollText } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { JobStatus, NoCollection, useAssets, useJobRunner } from "../components/assets";
import { Button, Card, Field, PageHeader, Select, Slider, Toggle, inputCls } from "../components/ui";
import { useApp } from "../state";

export default function Papers() {
  const { collection, meta, refresh } = useApp();
  const out = useAssets(collection?.id ?? null, "paper");
  const patterns = useAssets(collection?.id ?? null, "pattern");
  const [styles, setStyles] = useState<string[]>(["solid", "stripes", "polka", "gingham", "diamond"]);
  const [colors, setColors] = useState<string[]>([]);
  const [o, setO] = useState({ width: 3600, height: 3600, scale: 8, texture: "paper", texture_strength: 0.5, color_variants: 1,
    pattern_asset_id: 0, collection_name: "", format: "JPEG" });
  const [previews, setPreviews] = useState<Record<string, string>>({});
  const runner = useJobRunner(useCallback(() => { out.reload(); refresh(); }, [out, refresh]));

  useEffect(() => { if (collection) setColors(collection.palette.length ? collection.palette : ["#F5EEDC", "#7A1F2B", "#B8963E", "#1F5135"]); }, [collection]);

  const body = useCallback(() => ({
    collection_id: collection?.id, styles, colors, width: o.width, height: o.height, scale: o.scale, texture: o.texture,
    texture_strength: o.texture_strength, color_variants: o.color_variants, pattern_asset_id: o.pattern_asset_id || null,
    collection_name: o.collection_name || collection?.name, format: o.format,
  }), [collection, styles, colors, o]);

  useEffect(() => {
    if (!collection || !colors.length) return;
    let cancelled = false;
    const t = setTimeout(async () => {
      const next: Record<string, string> = {};
      for (const s of styles) {
        if (s === "damask_pattern" && !o.pattern_asset_id) continue;
        try {
          const b = await api.blob(`/api/studio/papers/preview?style=${s}`, body());
          next[s] = URL.createObjectURL(b);
        } catch { /* ignore preview errors */ }
      }
      if (!cancelled) setPreviews((old) => { Object.values(old).forEach(URL.revokeObjectURL); return next; });
    }, 500);
    return () => { cancelled = true; clearTimeout(t); };
  }, [collection, styles, colors, o, body]);

  if (!collection) return <NoCollection />;
  const allStyles = meta?.paper_styles ?? [];
  return (
    <>
      <PageHeader eyebrow="Creative" title="Digital Paper Studio" description="Generate coordinated paper collections from the collection palette — solids, stripes, dots, gingham, diamonds and pattern-based papers with optional paper, linen or watercolour texture." />
      <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
        <Card title="Preview" subtitle="Small previews; exports are full resolution">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
            {styles.map((s) => (
              <figure key={s} className="overflow-hidden rounded-xl border border-obsidian-600">
                {previews[s] ? <img src={previews[s]} alt={`${s} paper preview`} className="aspect-square w-full object-cover" /> : <div className="aspect-square animate-pulse bg-obsidian-700" />}
                <figcaption className="px-2 py-1.5 text-xs capitalize">{s.replace("_", " ")}</figcaption>
              </figure>
            ))}
          </div>
        </Card>
        <Card title="Paper settings">
          <div className="space-y-4">
            <Field label="Styles">
              <div className="grid grid-cols-2 gap-1.5">
                {allStyles.map((s) => (
                  <Toggle key={s} label={s.replace("_", " ")} checked={styles.includes(s)} onChange={(v) => setStyles(v ? [...styles, s] : styles.filter((x) => x !== s))} />
                ))}
              </div>
            </Field>
            {styles.includes("damask_pattern") && (
              <Select label="Pattern for pattern-based paper" value={String(o.pattern_asset_id)} onChange={(v) => setO({ ...o, pattern_asset_id: Number(v) })}
                options={[{ value: "0", label: "— choose a pattern —" }, ...patterns.assets.map((p) => ({ value: String(p.id), label: p.name }))]} />
            )}
            <Field label="Coordinated palette">
              <div className="flex flex-wrap gap-2">
                {colors.map((c, i) => <input key={i} type="color" value={c} aria-label={`Paper colour ${i + 1}`} onChange={(e) => setColors(colors.map((x, j) => (j === i ? e.target.value : x)))} />)}
              </div>
            </Field>
            <Slider label="Palette variations" min={1} max={6} value={o.color_variants} onChange={(v) => setO({ ...o, color_variants: v })} hint="Each variation rotates the palette for a coordinated set." />
            <Slider label="Pattern density" min={2} max={30} value={o.scale} onChange={(v) => setO({ ...o, scale: v })} />
            <Select label="Texture" value={o.texture} onChange={(v) => setO({ ...o, texture: v })} options={meta?.paper_textures ?? ["none"]} />
            <Slider label="Texture strength" min={0} max={2} step={0.1} value={o.texture_strength} onChange={(v) => setO({ ...o, texture_strength: v })} />
            <div className="grid grid-cols-2 gap-3">
              <Field label="Width (px)"><input type="number" className={inputCls} value={o.width} onChange={(e) => setO({ ...o, width: Number(e.target.value) })} /></Field>
              <Field label="Height (px)"><input type="number" className={inputCls} value={o.height} onChange={(e) => setO({ ...o, height: Number(e.target.value) })} /></Field>
            </div>
            <p className="text-xs text-ivory-500">3600 px = 12 in at 300 DPI (standard scrapbook paper).</p>
            <Field label="Paper collection name"><input className={inputCls} value={o.collection_name} placeholder={collection.name} onChange={(e) => setO({ ...o, collection_name: e.target.value })} /></Field>
            <Select label="Format" value={o.format} onChange={(v) => setO({ ...o, format: v })} options={["JPEG", "PNG"]} />
            <Button variant="gold" className="w-full" icon={<ScrollText className="h-4 w-4" />} disabled={!styles.length} busy={runner.busy}
              onClick={() => runner.run("/api/studio/papers", body(), "Digital paper batch")}>Generate {styles.length * o.color_variants} paper(s)</Button>
            <JobStatus job={runner.job} />
          </div>
        </Card>
      </div>
      <Card className="mt-6" title="Generated papers" subtitle={`${out.assets.length} paper(s)`}>
        <div className="grid grid-cols-3 gap-3 md:grid-cols-5 xl:grid-cols-8">
          {out.assets.map((a) => (
            <a key={a.id} href={`/api/assets/${a.id}/download`} className="overflow-hidden rounded-lg border border-obsidian-600 hover:border-gold-500" title={a.name}>
              <img src={`${a.thumb_url}?size=256`} alt={a.name} className="aspect-square w-full object-cover" loading="lazy" />
              <p className="truncate px-1.5 py-1 text-[11px]">{a.name}</p>
            </a>
          ))}
        </div>
      </Card>
    </>
  );
}
