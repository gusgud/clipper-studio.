import React, { useEffect, useState } from "react";
import { api, msg, setToken } from "../api";
import { Btn, Card, ErrorBox, Field, Spinner, inputCls } from "../ui";

export default function Auth({ onDone }: { onDone: () => void }) {
  const [setup, setSetup] = useState<boolean | null>(null);
  const [user, setUser] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { api("/auth/status").then((r) => setSetup(r.setup_required)).catch((e) => setErr(msg(e))); }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      const r = await api(setup ? "/auth/setup" : "/auth/login", { method: "POST", body: { username: user, password: pw } });
      setToken(r.token);
      onDone();
    } catch (x) { setErr(msg(x)); } finally { setBusy(false); }
  };

  if (setup === null && !err) return <Spinner />;
  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <Card className="w-full max-w-sm space-y-4">
        <h1 className="text-xl font-semibold">{setup ? "Buat akun pemilik" : "Masuk ke Clipper Studio"}</h1>
        {setup && <p className="text-sm text-muted">Ini hanya muncul sekali. Setelah dibuat, pendaftaran ditutup dan hanya akun ini yang bisa masuk.</p>}
        <form onSubmit={submit} className="space-y-4">
          <Field label="Username"><input className={inputCls} value={user} onChange={(e) => setUser(e.target.value)} autoCapitalize="none" autoComplete="username" required /></Field>
          <Field label="Password" hint={setup ? "Minimal 8 karakter." : undefined}>
            <input className={inputCls} type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete={setup ? "new-password" : "current-password"} minLength={8} required />
          </Field>
          <ErrorBox msg={err} />
          <Btn type="submit" className="w-full" disabled={busy}>{busy ? "Memproses..." : setup ? "Buat akun" : "Masuk"}</Btn>
        </form>
      </Card>
    </div>
  );
}
