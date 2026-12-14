import { CheckSquare, ImageOff, Square, Wand2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, fmtBytes, pollJob, type Asset, type Job } from "../api";
import { useApp } from "../state";
import { Button, Empty, Progress, StatusBadge, cx } from "./ui";

export function useAssets(collectionId: number | null, kinds: string, extra = "") {
  const [assets, setAssets] = useState<Asset[]>([]);
  const [loading, setLoading] = useState(false);
  const load = useCallback(async () => {
    if (!collectionId) {
      setAssets([]);
      return;
    }
    setLoading(true);
    try {
      setAssets(await api.get<Asset[]>(`/api/assets?collection_id=${collectionId}&kind=${kinds}${extra}`));
    } finally {
      setLoading(false);
    }
  }, [collectionId, kinds, extra]);
  useEffect(() => {
    load().catch(() => undefined);
  }, [load]);
  return { assets, loading, reload: load, setAssets };
}

export function Thumb({ asset, className, size = 512 }: { asset: Asset; className?: string; size?: 256 | 512 | 1024 }) {
  const [err, setErr] = useState(false);
  if (!asset.thumb_url || err)
    return <div className={cx("grid place-items-center bg-obsidian-700 text-ivory-500", className)}><ImageOff className="h-6 w-6" /></div>;
  return (
    <img src={`${asset.thumb_url}?size=${size}&v=${asset.sha256.slice(0, 8)}`} alt={asset.name || `${asset.kind} ${asset.id}`}
      loading="lazy" onError={() => setErr(true)} className={cx("object-contain", className)} />
  );
}

export function ResolutionLabel({ a }: { a: Asset }) {
  if (!a.width) return null;
  return (
    <span className="block text-[11px] leading-tight text-ivory-400">
      {a.width}×{a.height} px
      {a.upscaled && a.native_width ? (
        <span className="block text-amber-cf" title="Enlarged by interpolation — no new original detail">
          native {a.native_width}×{a.native_height} · {a.upscale_method}
        </span>
      ) : null}
    </span>
  );
}

export function AssetCard({ a, selected, onToggle, onOpen, checker = true }: {
  a: Asset; selected?: boolean; onToggle?: () => void; onOpen?: () => void; checker?: boolean;
}) {
  return (
    <div className={cx("group relative overflow-hidden rounded-xl border bg-obsidian-800 transition-all duration-200",
      selected ? "border-gold-500 shadow-[0_0_0_1px_#c9a24a,0_8px_30px_-12px_rgba(201,162,74,0.6)]" : "border-obsidian-600 hover:border-obsidian-500")}>
      <button type="button" onClick={onOpen ?? onToggle} className={cx("block aspect-square w-full", checker && a.has_alpha ? "checkerboard" : "bg-obsidian-700")}
        aria-label={`Open ${a.name || a.kind}`}>
        <Thumb asset={a} className="h-full w-full p-2" size={256} />
      </button>
      {onToggle && (
        <button type="button" onClick={onToggle} aria-pressed={!!selected} aria-label={selected ? "Deselect" : "Select"}
          className="absolute left-2 top-2 rounded-md bg-obsidian-900/80 p-1 text-gold-300">
          {selected ? <CheckSquare className="h-4 w-4" /> : <Square className="h-4 w-4" />}
        </button>
      )}
      <div className="space-y-1 border-t border-obsidian-600 px-2.5 py-2">
        <p className="truncate text-xs font-medium" title={a.name}>
          {a.sequence ? <span className="text-gold-400">#{String(a.sequence).padStart(3, "0")} </span> : null}
          {a.name || `${a.kind} ${a.id}`}
        </p>
        <div className="flex items-center justify-between gap-1">
          <span className="truncate text-[10px] uppercase text-ivory-500">{a.kind.replace("_", " ")} · {fmtBytes(a.size_bytes)}</span>
          <StatusBadge status={a.status} className="shrink-0 px-1.5! text-[9px]!" />
        </div>
        <ResolutionLabel a={a} />
      </div>
    </div>
  );
}

export function AssetSelector({ assets, selected, setSelected, onOpen, emptyText, loading }: {
  assets: Asset[]; selected: number[]; setSelected: (ids: number[]) => void; onOpen?: (a: Asset) => void;
  emptyText: string; loading?: boolean;
}) {
  const toggle = (id: number) => setSelected(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);
  if (!assets.length)
    return <Empty icon={<Wand2 className="h-8 w-8" />} title={loading ? "Loading…" : "Nothing here yet"}>{!loading && emptyText}</Empty>;
  return (
    <div>
      <div className="mb-3 flex items-center gap-2 text-xs text-ivory-400">
        <button className="hover:text-gold-300" onClick={() => setSelected(assets.map((a) => a.id))}>Select all</button>
        <span>·</span>
        <button className="hover:text-gold-300" onClick={() => setSelected([])}>Clear</button>
        <span className="ml-auto">{selected.length} of {assets.length} selected</span>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-6">
        {assets.map((a) => (
          <AssetCard key={a.id} a={a} selected={selected.includes(a.id)} onToggle={() => toggle(a.id)}
            onOpen={onOpen ? () => onOpen(a) : undefined} />
        ))}
      </div>
    </div>
  );
}

/** Runs a job-starting request, then polls the job until it finishes. */
export function useJobRunner(onDone?: (j: Job) => void) {
  const { toast } = useApp();
  const [job, setJob] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const run = useCallback(async (path: string, body: unknown, label: string) => {
    setBusy(true);
    try {
      const started = await api.post<Job>(path, body);
      setJob(started);
      const done = await pollJob(started.id, setJob);
      if (done.status === "failed") toast(`${label} failed: ${done.error}`, "error");
      else if (done.status === "needs_review") toast(`${label} finished — needs review: ${done.error}`, "warn");
      else toast(`${label} completed`);
      onDone?.(done);
      return done;
    } catch (e: any) {
      toast(`${label}: ${e.message}`, "error");
      return null;
    } finally {
      setBusy(false);
    }
  }, [toast, onDone]);
  return { job, busy, run, setJob };
}

export function JobStatus({ job }: { job: Job | null }) {
  if (!job) return null;
  return (
    <div className="space-y-2 rounded-xl border border-obsidian-600 bg-obsidian-900/60 p-3 text-sm animate-fade-in">
      <div className="flex items-center justify-between gap-2">
        <span>Job #{job.id} · <span className="text-ivory-400">{job.type.replace("_", " ")}</span></span>
        <StatusBadge status={job.status} />
      </div>
      {(job.status === "processing" || job.status === "queued") && <Progress value={job.progress} />}
      {job.error && <p className={job.status === "failed" ? "text-ruby-400" : "text-amber-cf"}>{job.error}</p>}
      {job.status === "failed" && (
        <Button variant="subtle" onClick={async () => {
          const j = await api.post<Job>(`/api/jobs/${job.id}/retry`);
          await pollJob(j.id);
          window.location.reload();
        }}>Retry job</Button>
      )}
      {job.result?.created_asset_ids && (
        <p className="text-xs text-ivory-400">Created {job.result.created_asset_ids.length} asset(s).</p>
      )}
    </div>
  );
}

export function NoCollection() {
  return <Empty title="Select or create a collection">Use the collection selector in the top bar, or create one under Projects &amp; Collections.</Empty>;
}
