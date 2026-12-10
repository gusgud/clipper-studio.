import React, { useEffect, useState } from "react";
import { RefreshCw, Trash2 } from "lucide-react";
import { api, fmtTime, msg } from "../api";
import { Btn, Card, Chips, ErrorBox, Progress, Spinner, StatusBadge, go, usePoll } from "../ui";

export default function Project({ id }: { id: string }) {
  const [p, setP] = useState<any>(null);
  const [err, setErr] = useState("");
  const [secs, setSecs] = useState(30);
  const [busy, setBusy] = useState(false);

  const load = () => api("/projects/" + id).then((r) => { setP(r); return r; }).catch((e) => setErr(msg(e)));
  useEffect(() => { load().then((r) => r && setSecs(r.options?.clip_seconds || 30)); }, [id]);
  const working = !!p && (p.status === "queued" || p.status === "processing");
  usePoll(load, 1500, working, [id]);

  const retry = async () => {
    setBusy(true); setErr("");
    try { await api(`/jobs/${p.job.id}/retry`, { method: "POST" }); await load(); } catch (e) { setErr(msg(e)); } finally { setBusy(false); }
  };
  const redetect = async () => {
    setBusy(true); setErr("");
    try { await api(`/projects/${id}/redetect`, { method: "POST", body: { clip_seconds: secs, max_clips: p.options?.max_clips || 5 } }); await load(); } catch (e) { setErr(msg(e)); } finally { setBusy(false); }
  };
  const remove = async () => {
    if (!confirm("Hapus proyek ini beserta semua klip dan file-nya?")) return;
    try { await api("/projects/" + id, { method: "DELETE" }); go("/history"); } catch (e) { setErr(msg(e)); }
  };

  if (!p) return err ? <ErrorBox msg={err} /> : <Spinner />;
  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <h1 className="text-xl font-semibold break-words min-w-0">{p.title || "Proyek"}</h1>
        <StatusBadge status={p.status} />
      </div>
      <ErrorBox msg={err} />

      {working && (
        <Card className="space-y-3">
          <div className="font-medium">{p.job?.message || "Menunggu giliran..."}</div>
          <Progress value={p.job?.progress || 0} />
          <div className="text-xs text-muted">Proses berjalan di server. Halaman ini boleh ditutup, hasilnya tersimpan di Riwayat. Di CPU gratis, video panjang bisa makan waktu lama.</div>
        </Card>
      )}

      {p.status === "failed" && (
        <Card className="space-y-3">
          <div className="text-red-300">{p.error || "Proses gagal."}</div>
          {p.job?.status === "failed" && <Btn onClick={retry} disabled={busy}><RefreshCw size={18} /> Coba lagi</Btn>}
        </Card>
      )}

      {p.status === "ready" && (
        <>
          {p.note && <Card className="text-sm text-amber-300">{p.note}</Card>}
          <h2 className="font-medium">Klip hasil AI ({p.clips.length})</h2>
          {p.clips.map((c: any, i: number) => (
            <button key={c.id} className="w-full text-left" onClick={() => go("/clip/" + c.id)}>
              <Card className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-medium min-w-0 break-words">{i + 1}. {c.title || "Klip"}</div>
                  <span className="shrink-0 rounded-full bg-accent/20 text-violet-300 text-sm px-3 py-1">{Math.round(c.score)}</span>
                </div>
                <div className="text-sm text-muted">{fmtTime(c.start)} – {fmtTime(c.end)} · {Math.round(c.end - c.start)} dtk{c.has_export ? " · sudah diekspor" : ""}</div>
                {c.reasons?.length > 0 && <div className="text-xs text-muted">{c.reasons.join(" · ")}</div>}
              </Card>
            </button>
          ))}
          <Card className="space-y-3">
            <div className="font-medium">Cari ulang klip</div>
            <div className="text-xs text-muted">Memakai transkrip yang sudah ada, jadi cepat. Klip lama dan hasil editnya diganti.</div>
            <Chips value={secs} onChange={setSecs} options={[15, 30, 45, 60].map((v) => ({ v, t: `${v} dtk` }))} />
            <Btn variant="ghost" onClick={redetect} disabled={busy}><RefreshCw size={18} /> Cari ulang</Btn>
          </Card>
        </>
      )}

      <Btn variant="danger" className="w-full" onClick={remove}><Trash2 size={18} /> Hapus proyek</Btn>
    </div>
  );
}
