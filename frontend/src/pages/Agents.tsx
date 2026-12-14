import { Bot, Copy, KeyRound, ShieldOff } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, fmtDate } from "../api";
import { Button, Card, Field, Modal, Notice, PageHeader, StatusBadge, Toggle, inputCls } from "../components/ui";
import { useApp } from "../state";

interface Key { id: number; name: string; agent_role: string; prefix: string; scopes: string[]; rate_limit_per_min: number | null; active: boolean; last_used_at: string | null; created_at: string; key?: string }
interface Log { id: number; action: string; summary: string; actor: string; actor_type: string; ip: string; created_at: string }

export default function Agents() {
  const { meta, toast } = useApp();
  const [keys, setKeys] = useState<Key[]>([]);
  const [log, setLog] = useState<Log[]>([]);
  const [form, setForm] = useState({ name: "", agent_role: "", scopes: [] as string[], rate: "" });
  const [creating, setCreating] = useState(false);
  const [newKey, setNewKey] = useState<Key | null>(null);

  const load = useCallback(async () => {
    setKeys(await api.get<Key[]>("/api/api-keys"));
    setLog(await api.get<Log[]>("/api/activity?limit=150"));
  }, []);
  useEffect(() => { load().catch((e) => toast(e.message, "error")); }, [load, toast]);

  const create = async () => {
    try {
      const k = await api.post<Key>("/api/api-keys", { name: form.name, agent_role: form.agent_role, scopes: form.scopes, rate_limit_per_min: form.rate ? Number(form.rate) : null });
      setNewKey(k);
      setCreating(false);
      load();
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  return (
    <>
      <PageHeader eyebrow="Integrations" title="Agents & API Access"
        description="Scoped API keys for Claude Managed Agents and Nexora Prime. Keys are shown once, stored only as hashes, rate-limited and every call is audited. Agents can request approval but never approve.">
        <Button variant="gold" icon={<KeyRound className="h-4 w-4" />} onClick={() => { setForm({ name: "", agent_role: "", scopes: [], rate: "" }); setCreating(true); }}>New API key</Button>
      </PageHeader>
      <div className="mb-6"><Notice>No connection to your existing Nexora Prime infrastructure is made from here. Give a key to an agent yourself; see <code>docs/AGENT_API.md</code> and the interactive reference at <a className="underline" href="/api/docs" target="_blank" rel="noreferrer">/api/docs</a>.</Notice></div>
      <div className="grid gap-6 xl:grid-cols-2">
        <Card title="API keys">
          <div className="space-y-3">
            {keys.map((k) => (
              <div key={k.id} className="rounded-xl border border-obsidian-600 bg-obsidian-900/50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2"><Bot className="h-4 w-4 text-gold-400" /><span className="font-medium">{k.name}</span><code className="text-xs text-ivory-500">{k.prefix}…</code></div>
                  <StatusBadge status={k.active ? "completed" : "rejected"} />
                </div>
                <p className="mt-1 text-xs text-ivory-400">{k.agent_role || "custom"} · {k.rate_limit_per_min ?? "default"} req/min · last used {fmtDate(k.last_used_at)}</p>
                <div className="mt-2 flex flex-wrap gap-1">{k.scopes.map((s) => <span key={s} className="rounded bg-midnight-800 px-1.5 py-0.5 text-[10px] text-midnight-300">{s}</span>)}</div>
                {k.active && <Button variant="danger" className="mt-3" icon={<ShieldOff className="h-4 w-4" />} onClick={async () => { if (window.confirm(`Revoke ${k.name}?`)) { await api.post(`/api/api-keys/${k.id}/revoke`); load(); } }}>Revoke</Button>}
              </div>
            ))}
            {!keys.length && <p className="text-sm text-ivory-400">No API keys yet.</p>}
          </div>
        </Card>
        <Card title="Audit log" subtitle="Every sign-in, change, job and agent call">
          <ul className="max-h-[70vh] divide-y divide-obsidian-700 overflow-y-auto text-sm">
            {log.map((l) => (
              <li key={l.id} className="py-2">
                <p>{l.summary || l.action}</p>
                <p className="text-xs text-ivory-500">{fmtDate(l.created_at)} · {l.actor_type} {l.actor.split(":")[2] ?? ""} · {l.action}{l.ip ? ` · ${l.ip}` : ""}</p>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <Modal open={creating} onClose={() => setCreating(false)} title="New API key" wide>
        <div className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
            <Field label="Name"><input className={inputCls} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. Image Production Agent (prod)" /></Field>
            <Field label="Agent role preset">
              <select className={inputCls} value={form.agent_role} onChange={(e) => setForm({ ...form, agent_role: e.target.value, scopes: meta?.agent_roles[e.target.value] ?? form.scopes, name: form.name || e.target.value })}>
                <option value="">Custom</option>
                {Object.keys(meta?.agent_roles ?? {}).map((r) => <option key={r}>{r}</option>)}
              </select>
            </Field>
          </div>
          <Field label="Scopes (least privilege)">
            <div className="grid gap-1.5 md:grid-cols-2">
              {Object.entries(meta?.scopes ?? {}).map(([s, d]) => (
                <Toggle key={s} label={s} hint={d} checked={form.scopes.includes(s)} onChange={(v) => setForm({ ...form, scopes: v ? [...form.scopes, s] : form.scopes.filter((x) => x !== s) })} />
              ))}
            </div>
          </Field>
          <Field label="Rate limit (requests / minute)" hint="Blank = server default"><input type="number" className={inputCls} value={form.rate} onChange={(e) => setForm({ ...form, rate: e.target.value })} /></Field>
          <div className="flex justify-end"><Button variant="gold" disabled={!form.name || !form.scopes.length} onClick={create}>Create key</Button></div>
        </div>
      </Modal>
      <Modal open={!!newKey} onClose={() => setNewKey(null)} title="Copy your new key">
        {newKey && (
          <div className="space-y-3">
            <Notice tone="warn">This key is shown only once. Store it in your agent’s secret manager — never in source code or chat.</Notice>
            <code className="block break-all rounded-lg bg-obsidian-900 p-3 text-sm text-gold-200">{newKey.key}</code>
            <Button icon={<Copy className="h-4 w-4" />} onClick={() => { navigator.clipboard.writeText(newKey.key ?? ""); toast("Copied"); }}>Copy</Button>
            <p className="text-xs text-ivory-400">Use it as the <code>X-API-Key</code> header.</p>
          </div>
        )}
      </Modal>
    </>
  );
}
