import { Eye, FileDown, Sticker } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { AssetSelector, JobStatus, NoCollection, useAssets, useJobRunner } from "../components/assets";
import { Button, Card, Field, PageHeader, Select, Slider, Toggle } from "../components/ui";
import { useApp } from "../state";

export default function Stickers() {
  const { collection, toast, refresh } = useApp();
  const src = useAssets(collection?.id ?? null, "cutout,enhanced");
  const stickers = useAssets(collection?.id ?? null, "sticker");
  const sheets = useAssets(collection?.id ?? null, "sticker_sheet");
  const [sel, setSel] = useState<number[]>([]);
  const [stSel, setStSel] = useState<number[]>([]);
  const [o, setO] = useState({ outline_px: 24, outline_color: "#FFFFFF", shadow: false, shadow_blur: 10, shadow_opacity: 0.35, dx: 8, dy: 10 });
  const [sheet, setSheet] = useState({ page: "letter", margin_in: 0.5, spacing_in: 0.25, sticker_size_in: 2, background: "" });
  const [preview, setPreview] = useState<string | null>(null);
  const done = useCallback(() => { stickers.reload(); sheets.reload(); refresh(); }, [stickers, sheets, refresh]);
  const runner = useJobRunner(done);
  const sheetRunner = useJobRunner(done);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);

  const stickerBody = (ids: number[]) => ({
    asset_ids: ids, outline_px: o.outline_px, outline_color: o.outline_color, shadow: o.shadow,
    shadow_offset: [o.dx, o.dy], shadow_blur: o.shadow_blur, shadow_opacity: o.shadow_opacity,
  });
  const sheetBody = { ...sheet, background: sheet.background || null };

  if (!collection) return <NoCollection />;
  return (
    <>
      <PageHeader eyebrow="Creative" title="Sticker Creation Studio" description="Die-cut style outlines, optional drop shadows and printable US Letter / A4 sheets as PNG and PDF." />
      <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
        <Card title="Transparent artwork"><AssetSelector assets={src.assets} selected={sel} setSelected={setSel} loading={src.loading} emptyText="Stickers need transparent cut-outs. Remove backgrounds first." /></Card>
        <Card title="Sticker style">
          <div className="space-y-4">
            <Slider label="Outline thickness" min={0} max={120} value={o.outline_px} suffix=" px" onChange={(v) => setO({ ...o, outline_px: v })} />
            <Field label="Outline colour">
              <div className="flex items-center gap-2">
                <input type="color" value={o.outline_color} onChange={(e) => setO({ ...o, outline_color: e.target.value })} aria-label="Outline colour" />
                {["#FFFFFF", "#B8963E", "#7A1F2B", "#1F5135", "#000000"].map((c) => (
                  <button key={c} className="h-6 w-6 rounded-full border border-obsidian-500" style={{ background: c }} onClick={() => setO({ ...o, outline_color: c })} aria-label={`Use ${c}`} />
                ))}
              </div>
            </Field>
            <Toggle label="Drop shadow" checked={o.shadow} onChange={(v) => setO({ ...o, shadow: v })} />
            {o.shadow && (
              <>
                <Slider label="Shadow blur" min={0} max={40} value={o.shadow_blur} onChange={(v) => setO({ ...o, shadow_blur: v })} />
                <Slider label="Shadow opacity" min={0} max={1} step={0.05} value={o.shadow_opacity} onChange={(v) => setO({ ...o, shadow_opacity: v })} />
                <div className="grid grid-cols-2 gap-3">
                  <Slider label="Offset X" min={-40} max={40} value={o.dx} onChange={(v) => setO({ ...o, dx: v })} />
                  <Slider label="Offset Y" min={-40} max={40} value={o.dy} onChange={(v) => setO({ ...o, dy: v })} />
                </div>
              </>
            )}
            <div className="flex flex-wrap gap-2">
              <Button icon={<Eye className="h-4 w-4" />} disabled={!sel.length} onClick={async () => {
                try { setPreview(URL.createObjectURL(await api.blob("/api/studio/stickers/preview", stickerBody([sel[0]])))); } catch (e: any) { toast(e.message, "error"); }
              }}>Preview</Button>
              <Button variant="gold" icon={<Sticker className="h-4 w-4" />} disabled={!sel.length} busy={runner.busy}
                onClick={() => runner.run("/api/studio/stickers", stickerBody(sel), "Sticker creation")}>Create {sel.length} sticker(s)</Button>
            </div>
            <JobStatus job={runner.job} />
            {preview && <div className="checkerboard-dark overflow-hidden rounded-xl p-3"><img src={preview} alt="Sticker preview" className="mx-auto max-h-72" /></div>}
          </div>
        </Card>
      </div>
      <div className="mt-6 grid gap-6 xl:grid-cols-[1fr_360px]">
        <Card title="Stickers" subtitle="Select stickers to lay out on printable sheets">
          <AssetSelector assets={stickers.assets} selected={stSel} setSelected={setStSel} loading={stickers.loading} emptyText="Created stickers appear here." />
        </Card>
        <Card title="Printable sheet">
          <div className="space-y-4">
            <Select label="Paper" value={sheet.page} onChange={(v) => setSheet({ ...sheet, page: v })} options={[{ value: "letter", label: "US Letter (8.5 × 11 in)" }, { value: "a4", label: "A4 (210 × 297 mm)" }]} />
            <Slider label="Sticker size" min={0.75} max={6} step={0.25} value={sheet.sticker_size_in} suffix=" in" onChange={(v) => setSheet({ ...sheet, sticker_size_in: v })} />
            <Slider label="Margin" min={0} max={1.5} step={0.05} value={sheet.margin_in} suffix=" in" onChange={(v) => setSheet({ ...sheet, margin_in: v })} />
            <Slider label="Spacing" min={0} max={1} step={0.05} value={sheet.spacing_in} suffix=" in" onChange={(v) => setSheet({ ...sheet, spacing_in: v })} />
            <Toggle label="White page background (otherwise transparent PNG)" checked={!!sheet.background} onChange={(v) => setSheet({ ...sheet, background: v ? "#FFFFFF" : "" })} />
            <Button variant="gold" className="w-full" icon={<FileDown className="h-4 w-4" />} disabled={!stSel.length} busy={sheetRunner.busy}
              onClick={() => sheetRunner.run("/api/studio/sticker-sheets", { asset_ids: stSel, sheet: sheetBody }, "Sticker sheet")}>Build sheet (PNG + PDF)</Button>
            <JobStatus job={sheetRunner.job} />
            <ul className="space-y-1 text-sm">
              {sheets.assets.map((s) => (
                <li key={s.id} className="flex items-center justify-between gap-2 rounded-lg border border-obsidian-600 px-3 py-2">
                  <span className="truncate">{s.name}</span>
                  <a className="text-xs text-gold-300 underline" href={`/api/assets/${s.id}/download`}>{s.format}</a>
                </li>
              ))}
            </ul>
          </div>
        </Card>
      </div>
    </>
  );
}
