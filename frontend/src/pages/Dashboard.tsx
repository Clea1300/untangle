import {
  Activity, Boxes, Database, FolderKanban, Image as ImageIcon, Layers, Package, Sparkles, Trophy, Upload,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, fmtBytes, fmtDate } from "../api";
import { Card, PageHeader, Progress, StatusBadge } from "../components/ui";
import { useApp } from "../state";

interface Dash {
  stats: Record<string, any>;
  recent_activity: { id: number; action: string; summary: string; actor: string; created_at: string }[];
}

function Stat({ label, value, icon, sub, to }: { label: string; value: ReactNode; icon: ReactNode; sub?: ReactNode; to?: string }) {
  const body = (
    <div className="group h-full rounded-2xl border border-obsidian-600/80 bg-gradient-to-br from-obsidian-800 to-obsidian-900 p-4 transition-all duration-300 hover:-translate-y-0.5 hover:border-gold-600/50">
      <div className="mb-3 flex items-center justify-between">
        <span className="text-[11px] font-medium uppercase tracking-[0.2em] text-ivory-400">{label}</span>
        <span className="text-gold-400 [&_svg]:h-4 [&_svg]:w-4">{icon}</span>
      </div>
      <p className="font-display text-4xl font-semibold tabular-nums text-ivory-50">{value}</p>
      {sub && <p className="mt-1 text-xs text-ivory-500">{sub}</p>}
    </div>
  );
  return to ? <Link to={to}>{body}</Link> : body;
}

export default function Dashboard() {
  const [d, setD] = useState<Dash | null>(null);
  const { projects, meta } = useApp();

  useEffect(() => {
    const load = () => api.get<Dash>("/api/dashboard").then(setD).catch(() => undefined);
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, []);

  const s = d?.stats ?? {};
  const pct = s.storage_quota_bytes ? s.storage_bytes / s.storage_quota_bytes : 0;

  return (
    <>
      <PageHeader eyebrow="Production overview" title="Welcome to the forge"
        description="Every figure below is read live from the database — nothing is estimated or pre-filled." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <Stat label="Projects" value={s.projects ?? "—"} icon={<FolderKanban />} to="/projects" />
        <Stat label="Collections" value={s.collections ?? "—"} icon={<Layers />} to="/projects" />
        <Stat label="Imported images" value={s.imported_images ?? "—"} icon={<Upload />} to="/import" />
        <Stat label="Illustrations" value={s.processed_illustrations ?? "—"} icon={<ImageIcon />} to="/separate"
          sub={`${s.cutouts ?? 0} cut-outs · ${s.enhanced ?? 0} enhanced`} />
        <Stat label="Completed products" value={s.completed_products ?? "—"} icon={<Trophy />}
          sub="Collections completed or approved" />
        <Stat label="Exported bundles" value={s.exported_bundles ?? "—"} icon={<Package />} to="/packages" />
        <Stat label="Processing jobs" value={s.jobs_total ?? "—"} icon={<Boxes />} to="/jobs"
          sub={`${s.jobs_active ?? 0} active · ${s.jobs_by_status?.failed ?? 0} failed`} />
        <Stat label="Creative assets" value={(s.stickers ?? 0) + (s.patterns ?? 0) + (s.papers ?? 0) + (s.previews ?? 0)}
          icon={<Sparkles />} sub={`${s.stickers ?? 0} stickers · ${s.patterns ?? 0} patterns · ${s.papers ?? 0} papers`} />
        <Stat label="Listings" value={s.listings ?? "—"} icon={<Activity />} to="/listings" />
        <Stat label="Storage" value={fmtBytes(s.storage_bytes ?? 0)} icon={<Database />}
          sub={<><Progress value={pct} className="mt-1.5" /><span className="mt-1 block">of {fmtBytes(s.storage_quota_bytes ?? 0)} quota</span></>} />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[1.4fr_1fr]">
        <Card title="Collection pipeline" subtitle="Status of every production stage per collection">
          <div className="space-y-4">
            {projects.map((p) => (
              <div key={p.id}>
                <p className="mb-2 font-display text-lg text-gold-200">{p.name}</p>
                <div className="space-y-2">
                  {p.collections.map((c) => {
                    const done = meta?.workflow_stages.filter((st) => ["completed", "approved", "exported"].includes(c.workflow?.[st.key]?.status)).length ?? 0;
                    const total = meta?.workflow_stages.length ?? 11;
                    const illus = c.counts.illustration ?? 0;
                    return (
                      <div key={c.id} className="rounded-xl border border-obsidian-600 bg-obsidian-900/50 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                          <span className="font-medium">{c.name}</span>
                          <span className="flex items-center gap-2 text-xs text-ivory-400">
                            {illus}/{c.target_count || "—"} illustrations · {done}/{total} stages
                            <StatusBadge status={c.status} />
                          </span>
                        </div>
                        <div className="mt-2 flex gap-1" aria-hidden>
                          {meta?.workflow_stages.map((st) => {
                            const stt = c.workflow?.[st.key]?.status ?? "queued";
                            const color = ({ completed: "bg-jade-400", approved: "bg-gold-400", exported: "bg-midnight-400",
                              processing: "bg-midnight-300 animate-pulse", needs_review: "bg-amber-cf", failed: "bg-ruby-500", queued: "bg-obsidian-600" } as Record<string, string>)[stt] ?? "bg-obsidian-600";
                            return <div key={st.key} title={`${st.label}: ${stt}`} className={`h-1.5 flex-1 rounded-full ${color}`} />;
                          })}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
            {!projects.length && <p className="text-sm text-ivory-400">No projects yet.</p>}
          </div>
        </Card>
        <Card title="Recent activity" subtitle="From the audit log">
          <ul className="divide-y divide-obsidian-700">
            {d?.recent_activity.map((r) => (
              <li key={r.id} className="py-2.5 text-sm">
                <p>{r.summary || r.action}</p>
                <p className="text-xs text-ivory-500">{fmtDate(r.created_at)} · {r.actor.split(":").slice(0, 1).join("")} · {r.action}</p>
              </li>
            ))}
            {d && !d.recent_activity.length && <li className="py-3 text-sm text-ivory-400">No activity yet.</li>}
          </ul>
        </Card>
      </div>
    </>
  );
}
