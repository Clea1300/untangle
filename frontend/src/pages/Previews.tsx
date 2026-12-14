import { Image as ImageIcon } from "lucide-react";
import { useCallback, useState } from "react";
import { AssetSelector, JobStatus, NoCollection, useAssets, useJobRunner } from "../components/assets";
import { Button, Card, Field, Notice, PageHeader, Select, Slider, Toggle, inputCls } from "../components/ui";
import { useApp } from "../state";

export default function Previews() {
  const { collection, projects, refresh } = useApp();
  const items = useAssets(collection?.id ?? null, "enhanced,cutout");
  const out = useAssets(collection?.id ?? null, "preview");
  const [sel, setSel] = useState<number[]>([]);
  const project = projects.find((p) => p.id === collection?.project_id);
  const [o, setO] = useState({ type: "sheet", title: "", width: 3000, height: 2250, columns: 0, watermark: true,
    watermark_text: "", background: "#14101C", accent: "#B8963E", text_color: "#F5EEDC", brand: "Nexora Studio", formats_line: "", item_noun: "illustrations" });
  const runner = useJobRunner(useCallback(() => { out.reload(); refresh(); }, [out, refresh]));

  if (!collection) return <NoCollection />;
  return (
    <>
      <PageHeader eyebrow="Step 8" title="Product Preview Generator" description="Marketplace listing graphics: collection preview sheets and cover images. Watermarks apply to these promotional previews only — never to purchased files (packaging refuses watermarked images)." />
      <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
        <Card title="Illustrations to feature" subtitle="Leave empty to use the best finished version of every illustration">
          <AssetSelector assets={items.assets} selected={sel} setSelected={setSel} loading={items.loading} emptyText="Process illustrations first." />
        </Card>
        <Card title="Design">
          <div className="space-y-4">
            <Select label="Graphic" value={o.type} onChange={(v) => setO({ ...o, type: v })} options={[{ value: "sheet", label: "Collection preview sheet" }, { value: "cover", label: "Product cover image" }]} />
            <Field label="Title"><input className={inputCls} value={o.title} placeholder={project?.name} onChange={(e) => setO({ ...o, title: e.target.value })} /></Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Width"><input type="number" className={inputCls} value={o.width} onChange={(e) => setO({ ...o, width: Number(e.target.value) })} /></Field>
              <Field label="Height"><input type="number" className={inputCls} value={o.height} onChange={(e) => setO({ ...o, height: Number(e.target.value) })} /></Field>
            </div>
            <div className="flex flex-wrap gap-1.5 text-xs">
              {[[3000, 2250, "Etsy 4:3"], [2000, 2000, "Square"], [1600, 2000, "4:5 portrait"], [2560, 1440, "16:9"]].map(([w, h, l]) => (
                <button key={l as string} className="rounded border border-obsidian-500 px-2 py-1 hover:border-gold-500" onClick={() => setO({ ...o, width: w as number, height: h as number })}>{l}</button>
              ))}
            </div>
            {o.type === "sheet" && <Slider label="Grid columns (0 = auto)" min={0} max={8} value={o.columns} onChange={(v) => setO({ ...o, columns: v })} />}
            <div className="grid grid-cols-3 gap-2">
              {(["background", "accent", "text_color"] as const).map((k) => (
                <Field key={k} label={k.replace("_", " ")}><input type="color" value={o[k]} onChange={(e) => setO({ ...o, [k]: e.target.value })} aria-label={k} /></Field>
              ))}
            </div>
            <Field label="Brand line"><input className={inputCls} value={o.brand} onChange={(e) => setO({ ...o, brand: e.target.value })} /></Field>
            <Field label="File format line" hint="Blank = generated from the real files (format, DPI, dimensions)."><input className={inputCls} value={o.formats_line} onChange={(e) => setO({ ...o, formats_line: e.target.value })} /></Field>
            <Toggle label="Watermark" checked={o.watermark} onChange={(v) => setO({ ...o, watermark: v })} />
            {o.watermark && <Field label="Watermark text"><input className={inputCls} value={o.watermark_text} placeholder="PREVIEW • NEXORA CLIPFORGE" onChange={(e) => setO({ ...o, watermark_text: e.target.value })} /></Field>}
            {!o.watermark && <Notice>Un-watermarked previews may be included in product packages.</Notice>}
            <Button variant="gold" className="w-full" icon={<ImageIcon className="h-4 w-4" />} busy={runner.busy}
              onClick={() => runner.run("/api/studio/previews", { collection_id: collection.id, asset_ids: sel.length ? sel : null, ...o, title: o.title || project?.name || collection.name }, "Preview generation")}>
              Generate {o.type === "sheet" ? "preview sheet" : "cover"}
            </Button>
            <JobStatus job={runner.job} />
          </div>
        </Card>
      </div>
      <Card className="mt-6" title="Generated previews">
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {out.assets.map((a) => (
            <a key={a.id} href={`/api/assets/${a.id}/download`} className="overflow-hidden rounded-xl border border-obsidian-600 hover:border-gold-500">
              <img src={`${a.thumb_url}?size=1024`} alt={a.name} className="w-full" loading="lazy" />
              <p className="px-3 py-2 text-xs">{a.name} · {a.width}×{a.height} {a.watermarked ? "· watermarked (promo only)" : ""}</p>
            </a>
          ))}
        </div>
        {!out.assets.length && <p className="text-sm text-ivory-400">No previews yet.</p>}
      </Card>
    </>
  );
}
