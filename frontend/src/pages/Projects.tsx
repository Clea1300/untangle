import { FolderPlus, Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type Collection, type Project } from "../api";
import { Button, Card, Field, Modal, PageHeader, StatusBadge, inputCls } from "../components/ui";
import { useApp } from "../state";

const LICENSE_HINT = "Placeholders: {product} {seller} {date} {contact}. Leave empty to use the default editable template.";

function PaletteInput({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {value.map((c, i) => (
        <span key={i} className="flex items-center gap-1 rounded-lg border border-obsidian-500 p-1">
          <input type="color" value={c} aria-label={`Palette color ${i + 1}`} className="h-7 w-9 cursor-pointer bg-transparent"
            onChange={(e) => onChange(value.map((x, j) => (j === i ? e.target.value : x)))} />
          <button type="button" className="px-1 text-ivory-500 hover:text-ruby-400" aria-label="Remove color"
            onClick={() => onChange(value.filter((_, j) => j !== i))}>×</button>
        </span>
      ))}
      {value.length < 8 && <Button type="button" variant="ghost" onClick={() => onChange([...value, "#c9a24a"])}>+ color</Button>}
    </div>
  );
}

function CollectionForm({ initial, projectId, onSaved, onClose }: {
  initial?: Collection; projectId: number; onSaved: () => void; onClose: () => void;
}) {
  const { meta, toast } = useApp();
  const [f, setF] = useState({
    name: initial?.name ?? "", description: initial?.description ?? "", theme: initial?.theme ?? "",
    season: initial?.season ?? "", palette: initial?.palette ?? ["#7A1F2B", "#B8963E", "#F5EEDC", "#1F5135"],
    target_count: initial?.target_count ?? 10,
    file_prefix: initial?.settings?.file_prefix ?? "", license_text: initial?.settings?.license_text ?? "",
    target_w: initial?.settings?.target_size?.[0] ?? "", target_h: initial?.settings?.target_size?.[1] ?? "",
  });
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const settings: Record<string, unknown> = { file_prefix: f.file_prefix, license_text: f.license_text || null };
      settings.target_size = f.target_w && f.target_h ? [Number(f.target_w), Number(f.target_h)] : null;
      const body = { name: f.name, description: f.description, theme: f.theme, season: f.season, palette: f.palette,
        target_count: Number(f.target_count), settings };
      if (initial) await api.patch(`/api/collections/${initial.id}`, body);
      else await api.post("/api/collections", { ...body, project_id: projectId });
      toast(initial ? "Collection updated" : "Collection created");
      onSaved();
      onClose();
    } catch (e: any) {
      toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-4">
      <Field label="Collection name"><input className={inputCls} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
      <Field label="Description"><textarea className={inputCls} rows={3} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Theme"><input className={inputCls} value={f.theme} onChange={(e) => setF({ ...f, theme: e.target.value })} /></Field>
        <Field label="Season">
          <select className={inputCls} value={f.season} onChange={(e) => setF({ ...f, season: e.target.value })}>
            <option value="">—</option>
            {meta?.seasons.map((s) => <option key={s}>{s}</option>)}
          </select>
        </Field>
        <Field label="Target illustrations"><input type="number" min={0} className={inputCls} value={f.target_count} onChange={(e) => setF({ ...f, target_count: Number(e.target.value) })} /></Field>
      </div>
      <Field label="Color palette"><PaletteInput value={f.palette} onChange={(palette) => setF({ ...f, palette })} /></Field>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="File name prefix" hint="e.g. gilded-christmas"><input className={inputCls} value={f.file_prefix} onChange={(e) => setF({ ...f, file_prefix: e.target.value })} /></Field>
        <Field label="Expected width (QC)"><input type="number" className={inputCls} value={f.target_w} onChange={(e) => setF({ ...f, target_w: e.target.value })} /></Field>
        <Field label="Expected height (QC)"><input type="number" className={inputCls} value={f.target_h} onChange={(e) => setF({ ...f, target_h: e.target.value })} /></Field>
      </div>
      <Field label="Custom license text (optional)" hint={LICENSE_HINT}>
        <textarea className={`${inputCls} font-mono text-xs`} rows={5} value={f.license_text} onChange={(e) => setF({ ...f, license_text: e.target.value })} />
      </Field>
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="gold" busy={busy} disabled={!f.name.trim()} onClick={save}>Save collection</Button>
      </div>
    </div>
  );
}

export default function Projects() {
  const { projects, refresh, toast, meta, setCollectionId, me } = useApp();
  const nav = useNavigate();
  const [newProject, setNewProject] = useState(false);
  const [pForm, setPForm] = useState({ name: "", description: "" });
  const [editProject, setEditProject] = useState<Project | null>(null);
  const [collForm, setCollForm] = useState<{ projectId: number; initial?: Collection } | null>(null);
  const [stageEdit, setStageEdit] = useState<Collection | null>(null);

  const saveProject = async () => {
    try {
      if (editProject) await api.patch(`/api/projects/${editProject.id}`, { ...pForm, palette: editProject.palette });
      else await api.post("/api/projects", pForm);
      toast(editProject ? "Project updated" : "Project created");
      setNewProject(false);
      setEditProject(null);
      await refresh();
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  const remove = async (kind: "projects" | "collections", id: number, name: string) => {
    if (!window.confirm(`Delete ${name}? This permanently removes its files.`)) return;
    try {
      await api.del(`/api/${kind}/${id}`);
      toast(`Deleted ${name}`);
      await refresh();
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  const setStage = async (c: Collection, stage: string, status: string) => {
    try {
      await api.put(`/api/collections/${c.id}/workflow/${stage}`, { status, note: "set manually" });
      await refresh();
      setStageEdit(null);
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  return (
    <>
      <PageHeader eyebrow="Library" title="Projects & Collections" description="Organise artwork into projects and themed collections. Collections are unlimited within your storage quota.">
        <Button variant="gold" icon={<FolderPlus className="h-4 w-4" />} onClick={() => { setPForm({ name: "", description: "" }); setNewProject(true); }}>New project</Button>
      </PageHeader>
      <div className="space-y-6">
        {projects.map((p) => (
          <Card key={p.id} title={p.name} subtitle={p.description}
            actions={<>
              <Button variant="ghost" icon={<Pencil className="h-4 w-4" />} onClick={() => { setPForm({ name: p.name, description: p.description }); setEditProject(p); }}>Edit</Button>
              <Button icon={<Plus className="h-4 w-4" />} onClick={() => setCollForm({ projectId: p.id })}>Add collection</Button>
              {me?.role === "owner" && <Button variant="danger" icon={<Trash2 className="h-4 w-4" />} onClick={() => remove("projects", p.id, p.name)}>Delete</Button>}
            </>}>
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {p.collections.map((c) => (
                <div key={c.id} className="flex flex-col rounded-xl border border-obsidian-600 bg-obsidian-900/50 p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="font-display text-lg leading-tight">{c.name}</p>
                      <p className="text-xs text-ivory-500">{[c.season, c.theme].filter(Boolean).join(" · ")}</p>
                    </div>
                    <StatusBadge status={c.status} />
                  </div>
                  <p className="mt-2 line-clamp-2 text-sm text-ivory-400">{c.description}</p>
                  <div className="mt-3 flex gap-1">{c.palette.map((col, i) => <span key={i} className="h-5 w-5 rounded-full border border-obsidian-500" style={{ background: col }} title={col} />)}</div>
                  <dl className="mt-3 grid grid-cols-3 gap-2 text-center text-xs">
                    {[["Sources", c.counts.source], ["Illustrations", c.counts.illustration], ["Target", c.target_count],
                      ["Cut-outs", c.counts.cutout], ["Stickers", c.counts.sticker], ["Packages", c.counts.package]].map(([k, v]) => (
                      <div key={k as string} className="rounded-lg bg-obsidian-800 py-1.5"><dt className="text-ivory-500">{k}</dt><dd className="font-display text-lg">{v ?? 0}</dd></div>
                    ))}
                  </dl>
                  <div className="mt-auto flex flex-wrap gap-2 pt-4">
                    <Button variant="subtle" onClick={() => { setCollectionId(c.id); nav("/import"); }}>Open in studio</Button>
                    <Button variant="ghost" onClick={() => setStageEdit(c)}>Workflow</Button>
                    <Button variant="ghost" aria-label="Edit collection" onClick={() => setCollForm({ projectId: p.id, initial: c })}><Pencil className="h-4 w-4" /></Button>
                    {me?.role === "owner" && <Button variant="ghost" aria-label="Delete collection" onClick={() => remove("collections", c.id, c.name)}><Trash2 className="h-4 w-4 text-ruby-400" /></Button>}
                  </div>
                </div>
              ))}
              {!p.collections.length && <p className="text-sm text-ivory-400">No collections yet.</p>}
            </div>
          </Card>
        ))}
      </div>

      <Modal open={newProject || !!editProject} onClose={() => { setNewProject(false); setEditProject(null); }} title={editProject ? "Edit project" : "New project"}>
        <div className="space-y-4">
          <Field label="Project name"><input className={inputCls} value={pForm.name} onChange={(e) => setPForm({ ...pForm, name: e.target.value })} /></Field>
          <Field label="Description"><textarea className={inputCls} rows={3} value={pForm.description} onChange={(e) => setPForm({ ...pForm, description: e.target.value })} /></Field>
          <div className="flex justify-end"><Button variant="gold" disabled={!pForm.name.trim()} onClick={saveProject}>Save</Button></div>
        </div>
      </Modal>
      <Modal open={!!collForm} onClose={() => setCollForm(null)} title={collForm?.initial ? "Edit collection" : "New collection"} wide>
        {collForm && <CollectionForm projectId={collForm.projectId} initial={collForm.initial} onSaved={refresh} onClose={() => setCollForm(null)} />}
      </Modal>
      <Modal open={!!stageEdit} onClose={() => setStageEdit(null)} title={`Workflow — ${stageEdit?.name ?? ""}`} wide>
        {stageEdit && (
          <div className="space-y-2">
            <p className="text-sm text-ivory-400">Stages update automatically as jobs run. You can override any stage manually (e.g. mark one approved after review).</p>
            {meta?.workflow_stages.map((st, i) => {
              const s = stageEdit.workflow?.[st.key];
              return (
                <div key={st.key} className="flex flex-wrap items-center gap-3 rounded-lg border border-obsidian-600 px-3 py-2">
                  <span className="w-6 font-display text-gold-400">{i + 1}</span>
                  <span className="min-w-48 flex-1 text-sm">{st.label}</span>
                  <StatusBadge status={s?.status ?? "queued"} />
                  <span className="hidden text-xs text-ivory-500 md:inline">{s?.note}</span>
                  <select className={`${inputCls} w-40`} value={s?.status ?? "queued"} aria-label={`Set ${st.label} status`}
                    onChange={(e) => setStage(stageEdit, st.key, e.target.value)}>
                    {["queued", "processing", "completed", "needs_review", "failed", "approved", "exported"].map((x) => <option key={x} value={x}>{x.replace("_", " ")}</option>)}
                  </select>
                </div>
              );
            })}
          </div>
        )}
      </Modal>
    </>
  );
}
