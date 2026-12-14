import { Eye, Wand2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { AssetSelector, JobStatus, NoCollection, useAssets, useJobRunner } from "../components/assets";
import { Button, Card, Field, Notice, PageHeader, Select, Slider, Toggle, inputCls } from "../components/ui";
import { useApp } from "../state";

export default function Enhance() {
  const { collection, meta, toast, refresh } = useApp();
  const src = useAssets(collection?.id ?? null, "cutout,illustration");
  const out = useAssets(collection?.id ?? null, "enhanced");
  const [sel, setSel] = useState<number[]>([]);
  const [o, setO] = useState({
    preset: "2048", target_width: 2400, target_height: 3000, fit: "contain", padding: 0, brightness: 1, contrast: 1,
    saturation: 1, sharpen: 0, denoise: 0, allow_upscale: true, upscale_provider: "", trim: true,
  });
  const [preview, setPreview] = useState<string | null>(null);
  const runner = useJobRunner(useCallback(() => { out.reload(); refresh(); }, [out, refresh]));
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);

  const payload = () => ({
    asset_ids: sel, preset: o.preset === "custom" ? null : o.preset,
    target_width: o.preset === "custom" ? o.target_width : null, target_height: o.preset === "custom" ? o.target_height : null,
    fit: o.fit, padding: o.padding, brightness: o.brightness, contrast: o.contrast, saturation: o.saturation,
    sharpen: o.sharpen, denoise: o.denoise, allow_upscale: o.allow_upscale, upscale_provider: o.upscale_provider || null, trim: o.trim,
  });

  const firstSel = src.assets.find((a) => a.id === sel[0]);
  const target = o.preset === "custom" ? [o.target_width, o.target_height] : [Number(o.preset), Number(o.preset)];
  const willUpscale = firstSel && (target[0] > firstSel.width || target[1] > firstSel.height);

  if (!collection) return <NoCollection />;
  return (
    <>
      <PageHeader eyebrow="Step 6" title="Image Enhancement Studio"
        description="Resize to marketplace presets with aspect ratio preserved, adjust tone, sharpen and denoise. All exports carry 300 DPI metadata." />
      <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
        <Card title="Source images" subtitle="Cut-outs and illustrations">
          <AssetSelector assets={src.assets} selected={sel} setSelected={setSel} loading={src.loading} emptyText="Remove backgrounds first, or enhance raw illustrations." />
        </Card>
        <Card title="Settings">
          <div className="space-y-4">
            <Select label="Export preset" value={o.preset} onChange={(v) => setO({ ...o, preset: v })}
              options={[...(meta?.enhance_presets ?? ["1024", "2048", "3000", "4096"]).map((p) => ({ value: p, label: `${p} × ${p} px` })), { value: "custom", label: "Custom dimensions" }]} />
            {o.preset === "custom" && (
              <div className="grid grid-cols-2 gap-3">
                <Field label="Width"><input type="number" className={inputCls} value={o.target_width} onChange={(e) => setO({ ...o, target_width: Number(e.target.value) })} /></Field>
                <Field label="Height"><input type="number" className={inputCls} value={o.target_height} onChange={(e) => setO({ ...o, target_height: Number(e.target.value) })} /></Field>
              </div>
            )}
            <Select label="Fit" value={o.fit} onChange={(v) => setO({ ...o, fit: v })} options={[
              { value: "contain", label: "Contain — keep aspect, transparent canvas" }, { value: "width", label: "Match width" },
              { value: "height", label: "Match height" }, { value: "exact", label: "Stretch exactly (distorts)" }]} />
            <Toggle label="Trim transparent margins first" checked={o.trim} onChange={(v) => setO({ ...o, trim: v })} />
            <Slider label="Transparent padding" min={0} max={400} value={o.padding} suffix=" px" onChange={(v) => setO({ ...o, padding: v })} />
            <Slider label="Brightness" min={0.5} max={1.5} step={0.01} value={o.brightness} onChange={(v) => setO({ ...o, brightness: v })} />
            <Slider label="Contrast" min={0.5} max={1.5} step={0.01} value={o.contrast} onChange={(v) => setO({ ...o, contrast: v })} />
            <Slider label="Saturation" min={0} max={2} step={0.01} value={o.saturation} onChange={(v) => setO({ ...o, saturation: v })} />
            <Slider label="Sharpen" min={0} max={3} step={0.1} value={o.sharpen} onChange={(v) => setO({ ...o, sharpen: v })} />
            <Slider label="Noise reduction" min={0} max={20} value={o.denoise} onChange={(v) => setO({ ...o, denoise: v })} />
            <Toggle label="Allow enlarging beyond native size" checked={o.allow_upscale} onChange={(v) => setO({ ...o, allow_upscale: v })}
              hint="Off = never enlarge; the image is centred at native size on the canvas." />
            {o.allow_upscale && (
              <Select label="Upscaler" value={o.upscale_provider} onChange={(v) => setO({ ...o, upscale_provider: v })} options={[
                { value: "", label: `Server default (${meta?.upscale_provider ?? "lanczos"})` }, { value: "lanczos", label: "Lanczos interpolation (CPU)" },
                { value: "onnx", label: "AI super-resolution (optional ONNX model)" }]} />
            )}
            {willUpscale && o.allow_upscale && (
              <Notice tone="warn">
                {firstSel?.width}×{firstSel?.height} will be enlarged to {target[0]}×{target[1]}. Interpolation does <b>not</b> create new original detail;
                files are labelled with their native resolution in the app, manifest and listings.
              </Notice>
            )}
            <div className="flex flex-wrap gap-2">
              <Button icon={<Eye className="h-4 w-4" />} disabled={!sel.length} onClick={async () => {
                try { setPreview(URL.createObjectURL(await api.blob("/api/studio/enhance/preview", payload()))); } catch (e: any) { toast(e.message, "error"); }
              }}>Preview tone</Button>
              <Button variant="gold" icon={<Wand2 className="h-4 w-4" />} busy={runner.busy} disabled={!sel.length}
                onClick={() => runner.run("/api/studio/enhance", payload(), "Enhancement")}>Enhance {sel.length}</Button>
            </div>
            <JobStatus job={runner.job} />
            {preview && <div className="checkerboard overflow-hidden rounded-xl"><img src={preview} alt="Tone preview" className="w-full" /></div>}
          </div>
        </Card>
      </div>
      <Card className="mt-6" title="Enhanced exports" subtitle="Amber labels mark files enlarged beyond their native resolution">
        <AssetSelector assets={out.assets} selected={[]} setSelected={() => undefined} loading={out.loading}
          onOpen={(a) => window.open(`${a.file_url}?download=true`, "_blank")} emptyText="Enhanced images will appear here." />
      </Card>
    </>
  );
}
