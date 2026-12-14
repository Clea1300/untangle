import { Check, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, fmtDate } from "../api";
import { Button, Card, PageHeader, StatusBadge, inputCls } from "../components/ui";
import { useApp } from "../state";

interface Approval { id: number; target_type: string; target_id: number; title: string; note: string; requested_by: string; status: string; decision_note: string; decided_at: string | null; created_at: string }

export default function Approvals() {
  const { toast, me, collection, refresh } = useApp();
  const [items, setItems] = useState<Approval[]>([]);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const load = useCallback(() => api.get<Approval[]>("/api/approvals").then(setItems).catch(() => undefined), []);
  useEffect(() => { load(); }, [load]);

  const decide = async (a: Approval, decision: "approved" | "rejected") => {
    try {
      await api.post(`/api/approvals/${a.id}/decide`, { decision, note: notes[a.id] ?? "" });
      toast(`${decision === "approved" ? "Approved" : "Rejected"}: ${a.title}`);
      load();
      refresh();
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  const requestCollection = async () => {
    if (!collection) return;
    await api.post("/api/approvals", { target_type: "collection", target_id: collection.id, title: `Final approval: ${collection.name}` })
      .then(() => { toast("Approval requested"); load(); refresh(); }).catch((e) => toast(e.message, "error"));
  };

  const pending = items.filter((i) => i.status === "pending");
  const done = items.filter((i) => i.status !== "pending");
  return (
    <>
      <PageHeader eyebrow="Step 11" title="Owner Approval" description="Agents and team tools can request approval; only the owner can decide. Approval never publishes anything — it records your sign-off.">
        {collection && <Button variant="gold" onClick={requestCollection}>Request final approval for “{collection.name}”</Button>}
      </PageHeader>
      <Card title={`Pending (${pending.length})`}>
        <div className="space-y-3">
          {pending.map((a) => (
            <div key={a.id} className="rounded-xl border border-obsidian-600 bg-obsidian-900/50 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="font-medium">{a.title}</p>
                  <p className="text-xs text-ivory-400">{a.target_type} #{a.target_id} · requested by {a.requested_by.split(":").slice(0, 1).join("")} {a.requested_by.split(":")[2]} · {fmtDate(a.created_at)}</p>
                  {a.note && <p className="mt-1 text-sm text-ivory-300">{a.note}</p>}
                </div>
                <StatusBadge status={a.status} />
              </div>
              {me?.role === "owner" && (
                <div className="mt-3 flex flex-wrap gap-2">
                  <input className={`${inputCls} max-w-md`} placeholder="Decision note (optional)" value={notes[a.id] ?? ""} onChange={(e) => setNotes({ ...notes, [a.id]: e.target.value })} />
                  <Button variant="gold" icon={<Check className="h-4 w-4" />} onClick={() => decide(a, "approved")}>Approve</Button>
                  <Button variant="danger" icon={<X className="h-4 w-4" />} onClick={() => decide(a, "rejected")}>Reject</Button>
                </div>
              )}
            </div>
          ))}
          {!pending.length && <p className="text-sm text-ivory-400">Nothing waiting for approval.</p>}
        </div>
      </Card>
      <Card className="mt-6" title="History">
        <ul className="divide-y divide-obsidian-700 text-sm">
          {done.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>{a.title} <span className="text-xs text-ivory-500">· {a.decision_note}</span></span>
              <span className="flex items-center gap-2 text-xs text-ivory-400">{fmtDate(a.decided_at)} <StatusBadge status={a.status} /></span>
            </li>
          ))}
          {!done.length && <li className="py-2 text-ivory-400">No decisions yet.</li>}
        </ul>
      </Card>
    </>
  );
}
