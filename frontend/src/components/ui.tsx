import { Loader2, X } from "lucide-react";
import { useEffect, type ButtonHTMLAttributes, type ReactNode } from "react";
import type { Status } from "../api";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

type Variant = "gold" | "ghost" | "outline" | "danger" | "subtle";

export function Button({
  variant = "outline", busy, icon, children, className, ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean; icon?: ReactNode }) {
  const styles: Record<Variant, string> = {
    gold: "bg-gradient-to-b from-gold-400 to-gold-600 text-obsidian-900 font-semibold shadow-[0_6px_20px_-8px_rgba(201,162,74,0.7)] hover:from-gold-300 hover:to-gold-500",
    outline: "border border-obsidian-500 bg-obsidian-800/60 text-ivory-100 hover:border-gold-500/60 hover:text-gold-200",
    ghost: "text-ivory-200 hover:bg-obsidian-700",
    subtle: "bg-midnight-700/60 text-ivory-100 hover:bg-midnight-500/60",
    danger: "border border-ruby-500/50 text-ruby-400 hover:bg-ruby-500/10",
  };
  return (
    <button
      {...rest}
      disabled={rest.disabled || busy}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-lg px-3.5 py-2 text-sm transition-all duration-200",
        "disabled:cursor-not-allowed disabled:opacity-50", styles[variant], className,
      )}
    >
      {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
}

export function Card({ title, actions, children, className, subtitle }: {
  title?: ReactNode; subtitle?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={cx("rounded-2xl border border-obsidian-600/80 bg-obsidian-800/70 backdrop-blur-sm p-5 animate-fade-in", className)}>
      {(title || actions) && (
        <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            {title && <h2 className="font-display text-xl font-semibold text-ivory-50">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-sm text-ivory-400">{subtitle}</p>}
          </div>
          {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

const STATUS_STYLE: Record<string, string> = {
  queued: "bg-obsidian-600 text-ivory-200",
  processing: "bg-midnight-500/40 text-midnight-300 animate-pulse",
  completed: "bg-jade-700/50 text-jade-300",
  needs_review: "bg-amber-cf/15 text-amber-cf",
  failed: "bg-ruby-500/15 text-ruby-400",
  approved: "bg-gold-500/20 text-gold-300",
  exported: "bg-midnight-400/25 text-midnight-300",
  rejected: "bg-ruby-500/15 text-ruby-400",
  draft: "bg-obsidian-600 text-ivory-200",
  pending: "bg-amber-cf/15 text-amber-cf",
};

export function StatusBadge({ status, className }: { status: Status | string; className?: string }) {
  return (
    <span className={cx("inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium uppercase tracking-wide",
      STATUS_STYLE[status] ?? STATUS_STYLE.queued, className)}>
      {String(status).replace("_", " ")}
    </span>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block space-y-1.5">
      <span className="text-xs font-medium uppercase tracking-wider text-ivory-400">{label}</span>
      {children}
      {hint && <span className="block text-xs text-ivory-500">{hint}</span>}
    </label>
  );
}

export const inputCls =
  "w-full rounded-lg border border-obsidian-500 bg-obsidian-900/70 px-3 py-2 text-sm text-ivory-100 placeholder:text-ivory-500 focus:border-gold-500 focus:outline-none";

export function Slider({ label, value, onChange, min, max, step = 1, suffix = "", hint }: {
  label: string; value: number; onChange: (v: number) => void; min: number; max: number; step?: number;
  suffix?: string; hint?: string;
}) {
  return (
    <label className="block space-y-1">
      <span className="flex justify-between text-xs uppercase tracking-wider text-ivory-400">
        <span>{label}</span>
        <span className="tabular-nums text-gold-300">{value}{suffix}</span>
      </span>
      <input type="range" className="w-full" min={min} max={max} step={step} value={value}
        onChange={(e) => onChange(Number(e.target.value))} aria-label={label} />
      {hint && <span className="block text-xs text-ivory-500">{hint}</span>}
    </label>
  );
}

export function Toggle({ label, checked, onChange, hint }: {
  label: string; checked: boolean; onChange: (v: boolean) => void; hint?: string;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-2.5 text-sm">
      <input type="checkbox" className="mt-0.5 h-4 w-4" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>
        {label}
        {hint && <span className="block text-xs text-ivory-500">{hint}</span>}
      </span>
    </label>
  );
}

export function Select({ value, onChange, options, label }: {
  value: string; onChange: (v: string) => void; options: (string | { value: string; label: string })[]; label: string;
}) {
  return (
    <Field label={label}>
      <select className={inputCls} value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => typeof o === "string"
          ? <option key={o} value={o}>{o.replace(/_/g, " ")}</option>
          : <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </Field>
  );
}

export function Modal({ open, onClose, title, children, wide }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-obsidian-950/80 p-4 backdrop-blur-sm"
      role="dialog" aria-modal="true" aria-label={title} onMouseDown={onClose}>
      <div className={cx("max-h-[90vh] w-full overflow-auto rounded-2xl border border-gold-700/40 bg-obsidian-800 p-6 shadow-2xl animate-fade-in",
        wide ? "max-w-5xl" : "max-w-lg")} onMouseDown={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-center justify-between">
          <h3 className="font-display text-2xl font-semibold">{title}</h3>
          <button onClick={onClose} className="rounded p-1 text-ivory-400 hover:text-ivory-100" aria-label="Close"><X className="h-5 w-5" /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-obsidian-500 px-6 py-12 text-center">
      {icon && <div className="mb-3 text-gold-500">{icon}</div>}
      <p className="font-display text-xl">{title}</p>
      {children && <div className="mt-2 max-w-md text-sm text-ivory-400">{children}</div>}
    </div>
  );
}

export function Progress({ value, className }: { value: number; className?: string }) {
  return (
    <div className={cx("h-1.5 w-full overflow-hidden rounded-full bg-obsidian-600", className)} role="progressbar"
      aria-valuenow={Math.round(value * 100)} aria-valuemin={0} aria-valuemax={100}>
      <div className="h-full rounded-full bg-gradient-to-r from-gold-600 to-gold-300 transition-all duration-500"
        style={{ width: `${Math.max(2, value * 100)}%` }} />
    </div>
  );
}

export function PageHeader({ title, eyebrow, children, description }: {
  title: string; eyebrow?: string; description?: ReactNode; children?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        {eyebrow && <p className="mb-1 text-xs font-medium uppercase tracking-[0.25em] text-gold-500">{eyebrow}</p>}
        <h1 className="font-display text-3xl font-semibold text-ivory-50 md:text-4xl">{title}</h1>
        {description && <p className="mt-1.5 max-w-3xl text-sm text-ivory-400">{description}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn" | "error" | "ok"; children: ReactNode }) {
  const t = {
    info: "border-midnight-400/40 bg-midnight-800/40 text-midnight-300",
    warn: "border-amber-cf/40 bg-amber-cf/10 text-amber-cf",
    error: "border-ruby-500/40 bg-ruby-500/10 text-ruby-400",
    ok: "border-jade-500/40 bg-jade-700/20 text-jade-300",
  }[tone];
  return <div className={cx("rounded-lg border px-3 py-2 text-sm", t)}>{children}</div>;
}
