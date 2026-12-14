import { RefreshCw, RotateCw, XCircle } from "lucide-react";
import { Fragment, useCallback, useEffect, useState } from "react";
import { api, fmtDate, type Job } from "../api";
import { Button, Card, PageHeader, Progress, StatusBadge, cx } from "../components/ui";
import { useApp } from "../state";

export default function Jobs() {
  const { toast } = useApp();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState<number | null>(null);

  const load = useCallback(() => api.get<Job[]>(`/api/jobs?limit=200${status ? `&status=${status}` : ""}`).then(setJobs).catch(() => undefined), [status]);
  useEffect(() => {
    load();
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [load]);

  const act = async (j: Job, action: "retry" | "cancel") => {
    try {
      await api.post(`/api/jobs/${j.id}/${action}`);
      toast(`Job #${j.id} ${action === "retry" ? "re-queued" : "cancelled"}`);
      load();
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  return (
    <>
      <PageHeader eyebrow="Operations" title="Processing Jobs" description="Every processing step is a persistent job. Failed jobs keep their error and can be retried; jobs interrupted by a restart are marked failed and are retryable.">
        <select className="rounded-lg border border-obsidian-500 bg-obsidian-900 px-3 py-2 text-sm" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status">
          <option value="">All statuses</option>
          {["queued", "processing", "completed", "needs_review", "failed"].map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}
        </select>
        <Button icon={<RefreshCw className="h-4 w-4" />} onClick={load}>Refresh</Button>
      </PageHeader>
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wider text-ivory-400">
              <tr><th className="py-2 pr-3">#</th><th className="pr-3">Type</th><th className="pr-3">Status</th><th className="pr-3">Progress</th><th className="pr-3">Attempts</th><th className="pr-3">By</th><th className="pr-3">Created</th><th /></tr>
            </thead>
            <tbody>
              {jobs.map((j) => (
                <Fragment key={j.id}>
                  <tr className={cx("cursor-pointer border-t border-obsidian-700 hover:bg-obsidian-700/40", open === j.id && "bg-obsidian-700/40")} onClick={() => setOpen(open === j.id ? null : j.id)}>
                    <td className="py-2 pr-3 tabular-nums">{j.id}</td>
                    <td className="pr-3">{j.type.replace("_", " ")}</td>
                    <td className="pr-3"><StatusBadge status={j.status} /></td>
                    <td className="w-32 pr-3"><Progress value={j.progress} /></td>
                    <td className="pr-3">{j.attempts}</td>
                    <td className="max-w-40 truncate pr-3 text-xs text-ivory-400">{j.created_by.split(":").slice(0, 1).join("") || "—"}</td>
                    <td className="pr-3 text-xs text-ivory-400">{fmtDate(j.created_at)}</td>
                    <td className="space-x-1 whitespace-nowrap text-right" onClick={(e) => e.stopPropagation()}>
                      {(j.status === "failed" || j.status === "needs_review") && <Button variant="ghost" icon={<RotateCw className="h-4 w-4" />} onClick={() => act(j, "retry")}>Retry</Button>}
                      {j.status === "queued" && <Button variant="ghost" icon={<XCircle className="h-4 w-4" />} onClick={() => act(j, "cancel")}>Cancel</Button>}
                    </td>
                  </tr>
                  {open === j.id && (
                    <tr className="bg-obsidian-900/60">
                      <td colSpan={8} className="p-3 text-xs">
                        {j.error && <p className="mb-2 text-ruby-400">{j.error}</p>}
                        <pre className="max-h-64 overflow-auto whitespace-pre-wrap text-ivory-300">{JSON.stringify({ params: j.params, result: j.result, started: j.started_at, finished: j.finished_at }, null, 2)}</pre>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
          {!jobs.length && <p className="py-6 text-center text-sm text-ivory-400">No jobs yet.</p>}
        </div>
      </Card>
    </>
  );
}
