import { useEffect, useState } from "react";
import { api, fmtBytes } from "../api";
import { Button, Card, Field, PageHeader, inputCls } from "../components/ui";
import { useApp } from "../state";

interface Overview {
  tenants: { id: number; name: string; plan: string; storage_bytes: number; active: boolean }[];
  usage_30d: { metric: string; total: number; events: number }[];
  config: Record<string, string | number | boolean>;
}

export default function SettingsPage() {
  const { toast, me } = useApp();
  const [pw, setPw] = useState({ current_password: "", new_password: "", confirm: "" });
  const [ov, setOv] = useState<Overview | null>(null);
  useEffect(() => { api.get<Overview>("/api/admin/overview").then(setOv).catch(() => undefined); }, []);

  const change = async () => {
    if (pw.new_password !== pw.confirm) return toast("Passwords do not match", "error");
    try {
      await api.post("/api/auth/change-password", { current_password: pw.current_password, new_password: pw.new_password });
      toast("Password changed");
      setPw({ current_password: "", new_password: "", confirm: "" });
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  return (
    <>
      <PageHeader eyebrow="Administration" title="Settings & Admin" description="Owner account, server configuration (read-only — change it with environment variables), usage tracking and retention." />
      <div className="grid gap-6 xl:grid-cols-2">
        <Card title="Owner account" subtitle={me?.email}>
          <div className="space-y-3">
            <Field label="Current password"><input type="password" className={inputCls} autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
            <Field label="New password (min 12 characters)"><input type="password" className={inputCls} autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
            <Field label="Confirm new password"><input type="password" className={inputCls} autoComplete="new-password" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} /></Field>
            <Button variant="gold" disabled={pw.new_password.length < 12} onClick={change}>Change password</Button>
          </div>
        </Card>
        <Card title="Server configuration">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
            {ov && Object.entries(ov.config).map(([k, v]) => (
              <div key={k} className="contents"><dt className="text-ivory-400">{k.replace(/_/g, " ")}</dt><dd>{String(v)}</dd></div>
            ))}
          </dl>
        </Card>
        <Card title="Workspaces (multi-tenant groundwork)" subtitle="Single private workspace during the MVP; billing and public sign-up are intentionally not implemented.">
          <ul className="space-y-2 text-sm">
            {ov?.tenants.map((t) => <li key={t.id} className="flex justify-between"><span>{t.name} · {t.plan}</span><span className="text-ivory-400">{fmtBytes(t.storage_bytes)}</span></li>)}
          </ul>
        </Card>
        <Card title="Usage — last 30 days" actions={<Button onClick={async () => { const r = await api.post<Record<string, number>>("/api/admin/retention/run"); toast(`Retention: ${JSON.stringify(r)}`); }}>Run retention cleanup</Button>}>
          <ul className="space-y-1 text-sm">
            {ov?.usage_30d.map((u) => <li key={u.metric} className="flex justify-between"><span>{u.metric}</span><span className="text-ivory-400">{u.metric === "upload_bytes" ? fmtBytes(u.total) : `${u.events} events`}</span></li>)}
            {ov && !ov.usage_30d.length && <li className="text-ivory-400">No usage recorded yet.</li>}
          </ul>
        </Card>
      </div>
    </>
  );
}
