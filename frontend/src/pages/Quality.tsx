import { Check, ListChecks, RotateCcw, X } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { api, type Asset } from "../api";
import { JobStatus, NoCollection, ResolutionLabel, Thumb, useAssets, useJobRunner } from "../components/assets";
import { Button, Card, Notice, PageHeader, StatusBadge, cx } from "../components/ui";
import { useApp } from "../state";

const FILTERS = ["all", "needs_review", "failed", "approved", "rejected", "completed"];

export default function Quality() {
  const { collection, toast, me, refresh } = useApp();
  const { assets, reload, loading } = useAssets(collection?.id ?? null, "illustration,cutout,enhanced,sticker");
  const [filter, setFilter] = useState("needs_review");
  const runner = useJobRunner(useCallback(() => { reload(); refresh(); }, [reload, refresh]));

  const shown = useMemo(() => assets.filter((a) => filter === "all" || a.status === filter), [assets, filter]);
  const counts = useMemo(() => Object.fromEntries(FILTERS.map((f) => [f, f === "all" ? assets.length : assets.filter((a) => a.status === f).length])), [assets]);

  const decide = async (a: Asset, decision: string) => {
    try {
      await api.post(`/api/assets/${a.id}/review`, { decision });
      reload();
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  if (!collection) return <NoCollection />;
  return (
    <>
      <PageHeader eyebrow="Step 7" title="Quality Control" description="Automated checks for resolution, leftover backgrounds, missing transparency, cropping, padding, duplicates, dimensions and corruption — then approve or reject by hand.">
        <Button variant="gold" icon={<ListChecks className="h-4 w-4" />} busy={runner.busy} onClick={() => runner.run("/api/studio/qc", { collection_id: collection.id }, "Quality check")}>Run checks on collection</Button>
      </PageHeader>
      <div className="mb-4 space-y-3">
        <Notice>Checks marked <b>heuristic</b> are statistical estimates and can be wrong in either direction — always confirm visually. Checks marked <b>exact</b> are deterministic facts.</Notice>
        <JobStatus job={runner.job} />
      </div>
      <div className="mb-4 flex flex-wrap gap-2">
        {FILTERS.map((f) => (
          <button key={f} onClick={() => setFilter(f)} className={cx("rounded-full border px-3 py-1 text-xs capitalize", filter === f ? "border-gold-500 text-gold-200" : "border-obsidian-500 text-ivory-300")}>
            {f.replace("_", " ")} ({counts[f]})
          </button>
        ))}
      </div>
      <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
        {shown.map((a) => (
          <Card key={a.id} className="p-4!">
            <div className="flex gap-4">
              <div className="checkerboard h-28 w-28 shrink-0 overflow-hidden rounded-lg"><Thumb asset={a} className="h-full w-full p-1" size={256} /></div>
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex items-center justify-between gap-2"><p className="truncate font-medium">{a.name || a.kind}</p><StatusBadge status={a.status} /></div>
                <p className="text-xs uppercase text-ivory-500">{a.kind} #{a.id}</p>
                <ResolutionLabel a={a} />
                {a.qc?.decision && <p className="text-xs text-ivory-400">Decision: {a.qc.decision}</p>}
              </div>
            </div>
            <ul className="mt-3 space-y-1 text-xs">
              {(a.qc?.checks ?? []).map((c) => (
                <li key={c.id} className="flex items-start gap-2">
                  <span className={cx("mt-1 h-2 w-2 shrink-0 rounded-full", c.status === "pass" ? "bg-jade-400" : c.status === "warn" ? "bg-amber-cf" : "bg-ruby-500")} />
                  <span className="flex-1"><b>{c.label}</b> — {c.detail}</span>
                  <span className="shrink-0 rounded bg-obsidian-700 px-1.5 text-[10px] text-ivory-400">{c.heuristic ? "heuristic" : "exact"}</span>
                </li>
              ))}
              {!a.qc?.checks && <li className="text-ivory-500">Not checked yet.</li>}
            </ul>
            <div className="mt-3 flex gap-2">
              {me?.role === "owner" && <Button variant="subtle" icon={<Check className="h-4 w-4" />} onClick={() => decide(a, "approve")}>Approve</Button>}
              <Button variant="danger" icon={<X className="h-4 w-4" />} onClick={() => decide(a, "reject")}>Reject</Button>
              <Button variant="ghost" icon={<RotateCcw className="h-4 w-4" />} onClick={() => decide(a, "reset")}>Reset</Button>
            </div>
          </Card>
        ))}
      </div>
      {!shown.length && <p className="text-sm text-ivory-400">{loading ? "Loading…" : "No assets match this filter."}</p>}
    </>
  );
}
