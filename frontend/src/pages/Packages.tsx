import { AlertTriangle, CheckCircle2, Download, Package } from "lucide-react";
import { useCallback, useState } from "react";
import { fmtBytes, fmtDate, type Asset } from "../api";
import { JobStatus, NoCollection, useAssets, useJobRunner } from "../components/assets";
import { Button, Card, Field, Modal, Notice, PageHeader, StatusBadge, Toggle, inputCls } from "../components/ui";
import { useApp } from "../state";

export default function Packages() {
  const { collection, projects, refresh } = useApp();
  const pkgs = useAssets(collection?.id ?? null, "package");
  const project = projects.find((p) => p.id === collection?.project_id);
  const [o, setO] = useState({ product_name: "", file_prefix: "", seller: "Nexus Legacy Holdings LLC", renumber: true,
    include_stickers: true, include_sticker_sheets: true, include_patterns: true, include_papers: true, include_previews: true });
  const [open, setOpen] = useState<Asset | null>(null);
  const runner = useJobRunner(useCallback(() => { pkgs.reload(); refresh(); }, [pkgs, refresh]));

  if (!collection) return <NoCollection />;
  const prefix = o.file_prefix || collection.settings?.file_prefix || collection.slug;
  return (
    <>
      <PageHeader eyebrow="Step 9" title="Digital Product Packaging" description="Build a validated ZIP: transparent PNGs with automatic names, optional extras, README, editable commercial-use license and a manifest. Every file is re-opened and checked after packing." />
      <div className="grid gap-6 xl:grid-cols-[380px_1fr]">
        <Card title="Package settings">
          <div className="space-y-4">
            <Field label="Product name"><input className={inputCls} value={o.product_name} placeholder={`${project?.name ?? ""} — ${collection.name}`} onChange={(e) => setO({ ...o, product_name: e.target.value })} /></Field>
            <Field label="File name prefix" hint={`Example: ${prefix}-001-rocking-horse.png`}><input className={inputCls} value={o.file_prefix} placeholder={prefix} onChange={(e) => setO({ ...o, file_prefix: e.target.value })} /></Field>
            <Field label="Seller (license)"><input className={inputCls} value={o.seller} onChange={(e) => setO({ ...o, seller: e.target.value })} /></Field>
            <Toggle label="Renumber illustrations 001, 002, …" checked={o.renumber} onChange={(v) => setO({ ...o, renumber: v })} />
            <p className="text-xs font-semibold uppercase tracking-widest text-gold-500">Include</p>
            <Toggle label="Stickers" checked={o.include_stickers} onChange={(v) => setO({ ...o, include_stickers: v })} />
            <Toggle label="Sticker sheets (PNG/PDF)" checked={o.include_sticker_sheets} onChange={(v) => setO({ ...o, include_sticker_sheets: v })} />
            <Toggle label="Seamless patterns" checked={o.include_patterns} onChange={(v) => setO({ ...o, include_patterns: v })} />
            <Toggle label="Digital papers" checked={o.include_papers} onChange={(v) => setO({ ...o, include_papers: v })} />
            <Toggle label="Un-watermarked previews" checked={o.include_previews} onChange={(v) => setO({ ...o, include_previews: v })} hint="Watermarked previews are always excluded." />
            <Notice>Illustrations use the best version of each: approved › enhanced › cut-out. Rejected files are skipped. Edit the license template in the collection settings.</Notice>
            <Button variant="gold" className="w-full" icon={<Package className="h-4 w-4" />} busy={runner.busy}
              onClick={() => runner.run("/api/studio/packages", { collection_id: collection.id, ...o, file_prefix: o.file_prefix || prefix }, "Packaging")}>Build ZIP package</Button>
            <JobStatus job={runner.job} />
          </div>
        </Card>
        <Card title="Packages" subtitle="Validated archives for this collection">
          <div className="space-y-3">
            {pkgs.assets.map((p) => {
              const problems: string[] = p.meta.problems ?? [];
              return (
                <div key={p.id} className="flex flex-wrap items-center gap-3 rounded-xl border border-obsidian-600 bg-obsidian-900/50 p-4">
                  {problems.length ? <AlertTriangle className="h-5 w-5 text-amber-cf" /> : <CheckCircle2 className="h-5 w-5 text-jade-300" />}
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">{p.meta.download_name ?? p.name}</p>
                    <p className="text-xs text-ivory-400">{p.meta.manifest?.file_count ?? 0} files · {fmtBytes(p.size_bytes)} · {fmtDate(p.created_at)} · {problems.length ? `${problems.length} problem(s)` : "all files validated"}</p>
                  </div>
                  <StatusBadge status={p.status} />
                  <Button variant="ghost" onClick={() => setOpen(p)}>Manifest</Button>
                  <a href={`/api/assets/${p.id}/download`}><Button variant="subtle" icon={<Download className="h-4 w-4" />}>Download</Button></a>
                </div>
              );
            })}
            {!pkgs.assets.length && <p className="text-sm text-ivory-400">No packages yet.</p>}
          </div>
        </Card>
      </div>
      <Modal open={!!open} onClose={() => setOpen(null)} title="Package manifest" wide>
        {open && (
          <div className="space-y-3">
            {(open.meta.problems ?? []).map((pr: string, i: number) => <Notice key={i} tone="warn">{pr}</Notice>)}
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="text-ivory-400"><tr><th className="py-1.5 pr-3">File</th><th className="pr-3">Type</th><th className="pr-3">Dimensions</th><th className="pr-3">Format</th><th>Size</th></tr></thead>
                <tbody>
                  {(open.meta.manifest?.files ?? []).map((f: any) => (
                    <tr key={f.path} className="border-t border-obsidian-700"><td className="py-1.5 pr-3 font-mono">{f.path}</td><td className="pr-3">{f.kind}</td>
                      <td className="pr-3">{f.width ? `${f.width}×${f.height}` : "—"}</td><td className="pr-3">{f.format ?? "—"}</td><td>{fmtBytes(f.bytes)}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Modal>
    </>
  );
}
