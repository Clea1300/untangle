import { FileWarning, ImagePlus, Trash2, UploadCloud } from "lucide-react";
import { useEffect, useRef, useState, type DragEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, fmtBytes, type Asset } from "../api";
import { AssetCard, NoCollection, useAssets } from "../components/assets";
import { Button, Card, Notice, PageHeader, Toggle } from "../components/ui";
import { useApp } from "../state";

interface Pending { file: File; url: string; width?: number; height?: number; alpha?: boolean; error?: string }
interface UploadResult { filename: string; error?: string; duplicate_of?: number; similar_to?: number[]; asset?: Asset }

const OK_TYPES = ["image/png", "image/jpeg", "image/webp"];

async function probe(file: File): Promise<Partial<Pending>> {
  const url = URL.createObjectURL(file);
  const img = new Image();
  img.src = url;
  await img.decode().catch(() => undefined);
  if (!img.naturalWidth) return { url, error: "Could not decode image" };
  let alpha = false;
  if (file.type !== "image/jpeg") {
    const c = document.createElement("canvas");
    const s = Math.min(1, 256 / Math.max(img.naturalWidth, img.naturalHeight));
    c.width = Math.max(1, Math.round(img.naturalWidth * s));
    c.height = Math.max(1, Math.round(img.naturalHeight * s));
    const ctx = c.getContext("2d")!;
    ctx.drawImage(img, 0, 0, c.width, c.height);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4) if (d[i] < 250) { alpha = true; break; }
  }
  return { url, width: img.naturalWidth, height: img.naturalHeight, alpha };
}

export default function ImportStudio() {
  const { collection, meta, toast, refresh } = useApp();
  const nav = useNavigate();
  const [pending, setPending] = useState<Pending[]>([]);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [allowDup, setAllowDup] = useState(false);
  const [results, setResults] = useState<UploadResult[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const { assets, reload } = useAssets(collection?.id ?? null, "source");
  const maxMb = meta?.limits.max_upload_mb ?? 50;

  useEffect(() => () => pending.forEach((p) => URL.revokeObjectURL(p.url)), [pending]);

  const addFiles = async (files: FileList | File[]) => {
    const list = Array.from(files);
    const probed = await Promise.all(list.map(async (file) => {
      if (!OK_TYPES.includes(file.type)) return { file, url: "", error: `Unsupported type ${file.type || "unknown"}` };
      if (file.size > maxMb * 1024 * 1024) return { file, url: "", error: `Exceeds ${maxMb} MB limit` };
      return { file, ...(await probe(file)) } as Pending;
    }));
    setPending((p) => [...p, ...probed]);
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDrag(false);
    if (e.dataTransfer.files?.length) addFiles(e.dataTransfer.files);
  };

  const upload = async () => {
    if (!collection) return;
    const good = pending.filter((p) => !p.error);
    if (!good.length) return;
    setBusy(true);
    try {
      const fd = new FormData();
      good.forEach((p) => fd.append("files", p.file, p.file.name));
      fd.append("project_id", String(collection.project_id));
      fd.append("collection_id", String(collection.id));
      fd.append("allow_duplicates", String(allowDup));
      const r = await api.form<{ results: UploadResult[]; imported: number; rejected: number }>("/api/uploads", fd);
      setResults(r.results);
      toast(`Imported ${r.imported} image(s)${r.rejected ? `, ${r.rejected} rejected` : ""}`, r.rejected ? "warn" : "ok");
      setPending([]);
      await Promise.all([reload(), refresh()]);
    } catch (e: any) {
      toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  };

  if (!collection) return <NoCollection />;

  return (
    <>
      <PageHeader eyebrow="Step 1" title="Image Import Studio"
        description={`Drag in AI-generated clipart sheets or single illustrations for “${collection.name}”. PNG, JPG and WebP up to ${maxMb} MB each. Originals are stored untouched.`} />
      <div className="grid gap-6 xl:grid-cols-[1.2fr_1fr]">
        <Card title="Upload">
          <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={onDrop}
            onClick={() => input.current?.click()} role="button" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && input.current?.click()}
            className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-14 text-center transition-all duration-300 ${drag ? "border-gold-400 bg-gold-500/5" : "border-obsidian-500 hover:border-gold-600/60"}`}>
            <UploadCloud className="mb-3 h-10 w-10 text-gold-400" />
            <p className="font-display text-2xl">Drop artwork here</p>
            <p className="mt-1 text-sm text-ivory-400">or click to browse · multiple files supported</p>
            <input ref={input} type="file" multiple accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" className="hidden"
              onChange={(e) => e.target.files && addFiles(e.target.files)} />
          </div>
          {pending.length > 0 && (
            <div className="mt-5 space-y-3">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4">
                {pending.map((p, i) => (
                  <div key={i} className="overflow-hidden rounded-xl border border-obsidian-600 bg-obsidian-900">
                    <div className="checkerboard aspect-square">{p.url && <img src={p.url} alt={p.file.name} className="h-full w-full object-contain" />}
                      {!p.url && <div className="grid h-full place-items-center bg-obsidian-700"><FileWarning className="h-8 w-8 text-ruby-400" /></div>}</div>
                    <div className="space-y-0.5 p-2 text-xs">
                      <p className="truncate font-medium" title={p.file.name}>{p.file.name}</p>
                      {p.error ? <p className="text-ruby-400">{p.error}</p> : (
                        <p className="text-ivory-400">{p.width}×{p.height} · {fmtBytes(p.file.size)} · {p.alpha ? "transparent" : "opaque"}</p>
                      )}
                      <button className="text-ivory-500 hover:text-ruby-400" onClick={() => setPending(pending.filter((_, j) => j !== i))}>Remove</button>
                    </div>
                  </div>
                ))}
              </div>
              <Toggle label="Allow exact duplicates" checked={allowDup} onChange={setAllowDup}
                hint="By default, files byte-identical to an existing upload are skipped. Visually similar files are flagged." />
              <div className="flex gap-2">
                <Button variant="gold" busy={busy} icon={<ImagePlus className="h-4 w-4" />} onClick={upload}>
                  Import {pending.filter((p) => !p.error).length} image(s)
                </Button>
                <Button variant="ghost" icon={<Trash2 className="h-4 w-4" />} onClick={() => setPending([])}>Clear</Button>
              </div>
            </div>
          )}
          {results.length > 0 && (
            <div className="mt-5 space-y-1.5">
              {results.map((r, i) => (
                <Notice key={i} tone={r.error ? (r.duplicate_of ? "warn" : "error") : r.similar_to?.length ? "warn" : "ok"}>
                  <b>{r.filename}</b>: {r.error ?? (r.similar_to?.length ? `imported — visually similar to source #${r.similar_to.join(", #")}` : "imported")}
                </Notice>
              ))}
            </div>
          )}
        </Card>
        <Card title="Source images in this collection" subtitle={`${assets.length} original(s)`}
          actions={assets.length ? <Button variant="subtle" onClick={() => nav("/separate")}>Detect illustrations →</Button> : undefined}>
          {assets.length ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {assets.map((a) => <AssetCard key={a.id} a={a} onOpen={() => nav(`/separate?source=${a.id}`)} />)}
            </div>
          ) : <p className="text-sm text-ivory-400">No source images yet. Upload artwork to begin.</p>}
        </Card>
      </div>
    </>
  );
}
