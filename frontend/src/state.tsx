import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { CheckCircle2, AlertTriangle, XCircle } from "lucide-react";
import { api, type Collection, type Me, type Meta, type Project } from "./api";

interface Toast { id: number; tone: "ok" | "warn" | "error"; text: string }

interface AppState {
  me: Me | null;
  meta: Meta | null;
  projects: Project[];
  collections: Collection[];
  collectionId: number | null;
  collection: Collection | null;
  setCollectionId: (id: number | null) => void;
  refresh: () => Promise<void>;
  toast: (text: string, tone?: Toast["tone"]) => void;
  setMe: (m: Me | null) => void;
}

const Ctx = createContext<AppState | null>(null);

export function useApp() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp outside provider");
  return v;
}

export function AppProvider({ children, me, setMe }: { children: ReactNode; me: Me | null; setMe: (m: Me | null) => void }) {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [collectionId, setCid] = useState<number | null>(() => {
    const v = localStorage.getItem("clipforge.collection");
    return v ? Number(v) : null;
  });
  const [toasts, setToasts] = useState<Toast[]>([]);

  const toast = useCallback((text: string, tone: Toast["tone"] = "ok") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, tone, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === "error" ? 7000 : 4000);
  }, []);

  const refresh = useCallback(async () => {
    const ps = await api.get<Project[]>("/api/projects");
    setProjects(ps);
  }, []);

  useEffect(() => {
    if (!me) return;
    api.get<Meta>("/api/meta").then(setMeta).catch(() => undefined);
    refresh().catch(() => undefined);
  }, [me, refresh]);

  const collections = useMemo(() => projects.flatMap((p) => p.collections ?? []), [projects]);

  useEffect(() => {
    if (collections.length && (collectionId === null || !collections.some((c) => c.id === collectionId))) {
      setCid(collections[0].id);
    }
  }, [collections, collectionId]);

  const setCollectionId = useCallback((id: number | null) => {
    setCid(id);
    if (id) localStorage.setItem("clipforge.collection", String(id));
  }, []);

  const collection = collections.find((c) => c.id === collectionId) ?? null;

  const value: AppState = {
    me, meta, projects, collections, collectionId, collection, setCollectionId, refresh, toast, setMe,
  };
  return (
    <Ctx.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(92vw,380px)] flex-col gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className="pointer-events-auto flex items-start gap-2 rounded-xl border border-obsidian-500 bg-obsidian-800/95 px-4 py-3 text-sm shadow-xl animate-fade-in">
            {t.tone === "ok" && <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-jade-300" />}
            {t.tone === "warn" && <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-cf" />}
            {t.tone === "error" && <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-ruby-400" />}
            <span className="break-words">{t.text}</span>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}
