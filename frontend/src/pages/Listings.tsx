import { Download, FileJson, Send, Sparkles, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, downloadBlob, type Listing } from "../api";
import { NoCollection } from "../components/assets";
import { Button, Card, Field, Notice, PageHeader, StatusBadge, Toggle, cx, inputCls } from "../components/ui";
import { useApp } from "../state";

function ListEditor({ value, onChange, label, max }: { value: string[]; onChange: (v: string[]) => void; label: string; max?: number }) {
  return (
    <Field label={`${label}${max ? ` (${value.length}/${max})` : ""}`} hint="Comma-separated">
      <textarea className={inputCls} rows={2} value={value.join(", ")} onChange={(e) => onChange(e.target.value.split(",").map((s) => s.trim()).filter(Boolean))} />
    </Field>
  );
}

export default function Listings() {
  const { collection, meta, toast, refresh } = useApp();
  const [items, setItems] = useState<Listing[]>([]);
  const [mk, setMk] = useState<string[]>(["etsy"]);
  const [active, setActive] = useState<Listing | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!collection) return;
    setItems(await api.get<Listing[]>(`/api/listings?collection_id=${collection.id}`));
  }, [collection]);
  useEffect(() => { load().catch(() => undefined); }, [load]);

  const generate = async () => {
    if (!collection) return;
    setBusy(true);
    try {
      const r = await api.post<Listing[]>("/api/listings/generate", { collection_id: collection.id, marketplaces: mk });
      toast(`Generated ${r.length} draft(s)`);
      await load();
      refresh();
      setActive(r[0]);
    } catch (e: any) {
      toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    if (!active) return;
    try {
      const r = await api.patch<Listing>(`/api/listings/${active.id}`, { fields: active.fields });
      setActive(r);
      toast(r.issues?.length ? `Saved with ${r.issues.length} issue(s)` : "Listing saved", r.issues?.length ? "warn" : "ok");
      load();
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  const requestApproval = async () => {
    if (!active) return;
    await save();
    await api.post("/api/approvals", { target_type: "listing", target_id: active.id, title: `${meta?.marketplaces[active.marketplace]}: ${active.fields.title}` })
      .then(() => { toast("Sent for owner approval"); load(); }).catch((e) => toast(e.message, "error"));
  };

  const exportAs = async (format: "json" | "csv") => {
    const res = await fetch(`/api/listings/export?format=${format}&collection_id=${collection?.id}`, { credentials: "same-origin" });
    downloadBlob(await res.blob(), `listings-${collection?.slug}.${format}`);
  };

  const f = active?.fields ?? {};
  const set = (k: string, v: unknown) => active && setActive({ ...active, fields: { ...active.fields, [k]: v } });
  const limits = f.limits ?? {};

  if (!collection) return <NoCollection />;
  return (
    <>
      <PageHeader eyebrow="Step 10" title="Marketplace Listing Assistant"
        description="Editable drafts built from this collection’s real files. Pricing is a heuristic, not market research. Nothing is ever published automatically — there are no marketplace integrations enabled.">
        <Button icon={<FileJson className="h-4 w-4" />} onClick={() => exportAs("json")}>Export JSON</Button>
        <Button icon={<Download className="h-4 w-4" />} onClick={() => exportAs("csv")}>Export CSV</Button>
      </PageHeader>
      <div className="grid gap-6 xl:grid-cols-[320px_1fr]">
        <div className="space-y-6">
          <Card title="Generate drafts">
            <div className="space-y-2">
              {Object.entries(meta?.marketplaces ?? {}).map(([k, label]) => (
                <Toggle key={k} label={label} checked={mk.includes(k)} onChange={(v) => setMk(v ? [...mk, k] : mk.filter((x) => x !== k))} />
              ))}
              <Button variant="gold" className="mt-3 w-full" busy={busy} disabled={!mk.length} icon={<Sparkles className="h-4 w-4" />} onClick={generate}>Generate</Button>
            </div>
          </Card>
          <Card title="Drafts">
            <ul className="space-y-1.5">
              {items.map((l) => (
                <li key={l.id}>
                  <button onClick={async () => setActive(await api.get<Listing>(`/api/listings/${l.id}`))}
                    className={cx("w-full rounded-lg border px-3 py-2 text-left text-sm", active?.id === l.id ? "border-gold-500 bg-midnight-800/40" : "border-obsidian-600 hover:border-obsidian-500")}>
                    <span className="flex items-center justify-between gap-2"><span className="font-medium">{meta?.marketplaces[l.marketplace]}</span><StatusBadge status={l.status} /></span>
                    <span className="line-clamp-1 text-xs text-ivory-400">{l.fields.title}</span>
                  </button>
                </li>
              ))}
              {!items.length && <li className="text-sm text-ivory-400">No drafts yet.</li>}
            </ul>
          </Card>
        </div>
        {active ? (
          <Card title={`${meta?.marketplaces[active.marketplace]} listing #${active.id}`} subtitle={`Source: ${active.source} · status: ${active.status}`}
            actions={<>
              <Button variant="danger" icon={<Trash2 className="h-4 w-4" />} onClick={async () => { await api.del(`/api/listings/${active.id}`); setActive(null); load(); }}>Delete</Button>
              <Button onClick={save}>Save</Button>
              <Button variant="gold" icon={<Send className="h-4 w-4" />} onClick={requestApproval}>Request approval</Button>
            </>}>
            <div className="space-y-4">
              {active.issues?.map((i) => <Notice key={i} tone="warn">{i}</Notice>)}
              <Field label={`Title (${(f.title ?? "").length}/${limits.title_max ?? "—"})`}><input className={inputCls} value={f.title ?? ""} onChange={(e) => set("title", e.target.value)} /></Field>
              {active.marketplace === "shopify" && (
                <div className="grid gap-4 md:grid-cols-2">
                  <Field label="SEO title"><input className={inputCls} value={f.seo_title ?? ""} onChange={(e) => set("seo_title", e.target.value)} /></Field>
                  <Field label="Meta description"><input className={inputCls} value={f.meta_description ?? ""} onChange={(e) => set("meta_description", e.target.value)} /></Field>
                </div>
              )}
              <Field label="Description"><textarea className={`${inputCls} font-mono text-xs`} rows={14} value={f.description ?? ""} onChange={(e) => set("description", e.target.value)} /></Field>
              <ListEditor label="Search tags" max={limits.tags_max} value={f.tags ?? []} onChange={(v) => set("tags", v)} />
              <ListEditor label="SEO keywords" value={f.seo_keywords ?? []} onChange={(v) => set("seo_keywords", v)} />
              <div className="grid gap-4 md:grid-cols-3">
                <Field label="Suggested price (USD)" hint={f.price?.basis}>
                  <input type="number" step="0.01" className={inputCls} value={f.price?.suggested ?? ""} onChange={(e) => set("price", { ...f.price, suggested: Number(e.target.value) })} />
                </Field>
                <Field label="Range"><p className="py-2 text-sm">${f.price?.low} – ${f.price?.high}</p></Field>
                <Field label="Category"><input className={inputCls} value={f.category ?? ""} onChange={(e) => set("category", e.target.value)} /></Field>
              </div>
              <ListEditor label="File specifications" value={f.file_specifications ?? []} onChange={(v) => set("file_specifications", v)} />
              <Field label="AI-generated content disclosure"><textarea className={inputCls} rows={3} value={f.ai_disclosure ?? ""} onChange={(e) => set("ai_disclosure", e.target.value)} /></Field>
              <Field label="Promotional captions">
                <div className="space-y-2">
                  {(f.captions ?? []).map((c: string, i: number) => (
                    <textarea key={i} className={inputCls} rows={2} value={c} onChange={(e) => set("captions", f.captions.map((x: string, j: number) => (j === i ? e.target.value : x)))} />
                  ))}
                </div>
              </Field>
            </div>
          </Card>
        ) : <Card><p className="text-sm text-ivory-400">Generate or select a draft to edit it.</p></Card>}
      </div>
    </>
  );
}
