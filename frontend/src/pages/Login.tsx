import { Lock, Sparkles } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { api, type Me } from "../api";
import { Button, Field, Notice, inputCls } from "../components/ui";

export default function Login({ onLogin }: { onLogin: (m: Me) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [ownerConfigured, setOwnerConfigured] = useState(true);

  useEffect(() => {
    api.get<{ owner_configured: boolean }>("/api/auth/status").then((s) => setOwnerConfigured(s.owner_configured)).catch(() => undefined);
  }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post("/api/auth/login", { email, password });
      onLogin(await api.get<Me>("/api/auth/me"));
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-full place-items-center px-4 py-10">
      <div className="w-full max-w-md animate-fade-in">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-5 grid h-16 w-16 place-items-center rounded-2xl border border-gold-600/50 bg-gradient-to-br from-midnight-700 to-obsidian-900 shadow-[0_0_50px_-10px_rgba(201,162,74,0.6)]">
            <Sparkles className="h-8 w-8 text-gold-300" />
          </div>
          <h1 className="font-display text-4xl font-semibold tracking-[0.14em] gold-text animate-shimmer">NEXORA CLIPFORGE™</h1>
          <p className="mt-2 font-display text-lg italic text-ivory-200">Imagine. Refine. Create. Sell.</p>
        </div>
        <form onSubmit={submit} className="space-y-4 rounded-2xl border border-obsidian-600 bg-obsidian-800/80 p-6 backdrop-blur">
          {!ownerConfigured && (
            <Notice tone="warn">
              No owner account exists yet. Set <code>CLIPFORGE_OWNER_EMAIL</code> and <code>CLIPFORGE_OWNER_PASSWORD</code> on the
              server, or run <code>python -m app.cli create-owner</code>. Public registration is disabled.
            </Notice>
          )}
          <Field label="Email">
            <input className={inputCls} type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </Field>
          <Field label="Password">
            <input className={inputCls} type="password" autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} required />
          </Field>
          {error && <Notice tone="error">{error}</Notice>}
          <Button variant="gold" className="w-full py-2.5" busy={busy} icon={<Lock className="h-4 w-4" />} type="submit">
            Enter the studio
          </Button>
          <p className="text-center text-xs text-ivory-500">Private owner access · Nexus Legacy Holdings LLC</p>
        </form>
      </div>
    </div>
  );
}
