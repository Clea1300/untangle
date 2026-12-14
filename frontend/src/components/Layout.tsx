import {
  BadgeCheck, Bot, Boxes, ChevronsLeft, ChevronsRight, Crop, Eraser, FolderKanban, Grid3x3, Image as ImageIcon,
  LayoutDashboard, ListChecks, LogOut, Menu, Package, ScrollText, Settings, Sparkles, Sticker, Store, Upload,
  Wand2, X,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { api } from "../api";
import { useApp } from "../state";
import { cx, inputCls } from "./ui";

const NAV: { group: string; items: { to: string; label: string; icon: ReactNode }[] }[] = [
  { group: "Studio", items: [
    { to: "/", label: "Dashboard", icon: <LayoutDashboard /> },
    { to: "/projects", label: "Projects & Collections", icon: <FolderKanban /> },
  ] },
  { group: "Production", items: [
    { to: "/import", label: "Import Studio", icon: <Upload /> },
    { to: "/separate", label: "Clipart Separation", icon: <Crop /> },
    { to: "/background", label: "Background Removal", icon: <Eraser /> },
    { to: "/enhance", label: "Enhancement", icon: <Wand2 /> },
  ] },
  { group: "Creative", items: [
    { to: "/stickers", label: "Sticker Studio", icon: <Sticker /> },
    { to: "/patterns", label: "Seamless Patterns", icon: <Grid3x3 /> },
    { to: "/papers", label: "Digital Papers", icon: <ScrollText /> },
    { to: "/previews", label: "Product Previews", icon: <ImageIcon /> },
  ] },
  { group: "Business", items: [
    { to: "/quality", label: "Quality Control", icon: <ListChecks /> },
    { to: "/packages", label: "Packaging", icon: <Package /> },
    { to: "/listings", label: "Listing Assistant", icon: <Store /> },
    { to: "/approvals", label: "Approvals", icon: <BadgeCheck /> },
    { to: "/jobs", label: "Processing Jobs", icon: <Boxes /> },
    { to: "/agents", label: "Agents & API", icon: <Bot /> },
    { to: "/settings", label: "Settings & Admin", icon: <Settings /> },
  ] },
];

function Brand({ compact }: { compact: boolean }) {
  return (
    <div className="flex items-center gap-3 px-2">
      <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-gold-600/50 bg-gradient-to-br from-midnight-700 to-obsidian-900 shadow-[0_0_24px_-6px_rgba(201,162,74,0.5)]">
        <Sparkles className="h-5 w-5 text-gold-300" aria-hidden />
      </div>
      {!compact && (
        <div className="leading-tight">
          <p className="font-display text-lg font-semibold tracking-[0.12em] gold-text">NEXORA</p>
          <p className="-mt-0.5 text-[10px] font-semibold tracking-[0.42em] text-ivory-200">CLIPFORGE™</p>
        </div>
      )}
    </div>
  );
}

export function CollectionPicker({ className }: { className?: string }) {
  const { projects, collectionId, setCollectionId } = useApp();
  return (
    <select aria-label="Active collection" className={cx(inputCls, "max-w-full", className)} value={collectionId ?? ""}
      onChange={(e) => setCollectionId(Number(e.target.value))}>
      {projects.length === 0 && <option value="">No collections yet</option>}
      {projects.map((p) => (
        <optgroup key={p.id} label={p.name}>
          {p.collections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </optgroup>
      ))}
    </select>
  );
}

export default function Layout({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("clipforge.sidebar") === "1");
  const [mobileOpen, setMobileOpen] = useState(false);
  const { me, setMe } = useApp();
  const loc = useLocation();

  const toggle = () => {
    setCollapsed((c) => {
      localStorage.setItem("clipforge.sidebar", c ? "0" : "1");
      return !c;
    });
  };

  const logout = async () => {
    await api.post("/api/auth/logout").catch(() => undefined);
    setMe(null);
  };

  const nav = (compact: boolean) => (
    <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-6" aria-label="Main">
      {NAV.map((g) => (
        <div key={g.group}>
          {!compact && <p className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-[0.3em] text-ivory-500">{g.group}</p>}
          <ul className="space-y-0.5">
            {g.items.map((it) => (
              <li key={it.to}>
                <NavLink to={it.to} end={it.to === "/"} title={compact ? it.label : undefined}
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) => cx(
                    "group flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-all duration-200 [&_svg]:h-[18px] [&_svg]:w-[18px] [&_svg]:shrink-0",
                    isActive
                      ? "bg-gradient-to-r from-midnight-700 to-midnight-800/40 text-gold-200 shadow-[inset_2px_0_0_#c9a24a]"
                      : "text-ivory-200 hover:bg-obsidian-700 hover:text-ivory-50",
                    compact && "justify-center px-0",
                  )}>
                  {it.icon}
                  {!compact && <span>{it.label}</span>}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );

  return (
    <div className="flex h-full">
      {/* Desktop sidebar */}
      <aside className={cx("hidden shrink-0 flex-col border-r border-obsidian-600/70 bg-obsidian-950/70 pt-5 backdrop-blur transition-[width] duration-300 lg:flex",
        collapsed ? "w-[76px]" : "w-64")}>
        <div className="mb-6"><Brand compact={collapsed} /></div>
        {nav(collapsed)}
        <button onClick={toggle} className="m-3 flex items-center justify-center gap-2 rounded-lg border border-obsidian-600 py-2 text-xs text-ivory-400 hover:text-gold-300"
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
          {collapsed ? <ChevronsRight className="h-4 w-4" /> : <><ChevronsLeft className="h-4 w-4" /> Collapse</>}
        </button>
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true">
          <div className="absolute inset-0 bg-obsidian-950/80" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 flex w-72 flex-col bg-obsidian-900 pt-5 animate-fade-in">
            <div className="mb-6 flex items-center justify-between pr-3">
              <Brand compact={false} />
              <button onClick={() => setMobileOpen(false)} aria-label="Close menu"><X className="h-5 w-5" /></button>
            </div>
            {nav(false)}
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-obsidian-600/60 bg-obsidian-900/80 px-4 py-3 backdrop-blur md:px-6">
          <button className="lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open menu"><Menu className="h-5 w-5" /></button>
          <p className="hidden font-display text-sm italic text-gold-300/90 xl:block">Imagine. Refine. Create. Sell.</p>
          <div className="ml-auto flex min-w-0 items-center gap-3">
            {loc.pathname !== "/" && loc.pathname !== "/settings" && loc.pathname !== "/agents" && (
              <CollectionPicker className="w-[min(60vw,340px)]" />
            )}
            <span className="hidden text-xs text-ivory-400 md:inline">{me?.email}</span>
            <button onClick={logout} className="rounded-lg p-2 text-ivory-400 hover:bg-obsidian-700 hover:text-ivory-100" aria-label="Sign out" title="Sign out">
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </header>
        <main className="min-w-0 flex-1 overflow-y-auto px-4 py-6 md:px-8 md:py-8">
          <div className="mx-auto max-w-[1500px]">{children}</div>
          <footer className="mx-auto mt-12 max-w-[1500px] border-t border-obsidian-700 pt-4 text-xs text-ivory-500">
            Nexora ClipForge™ · © Nexus Legacy Holdings LLC · Private production studio
          </footer>
        </main>
      </div>
    </div>
  );
}
