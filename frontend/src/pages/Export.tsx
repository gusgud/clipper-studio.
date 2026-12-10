import React, { useEffect, useState } from "react";
import { ArrowLeft, Download, RefreshCw } from "lucide-react";
import { api, mediaUrl, msg } from "../api";
import { Btn, Card, ErrorBox, Progress, Spinner, go, usePoll } from "../ui";

const SIZES: Record<string, string> = { "9:16": "1080x1920", "16:9": "1920x1080", "1:1": "1080x1080" };

export default function ExportPage({ id }: { id: string }) {
  const [c, setC] = useState<any>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState("");

  const load = () => api("/clips/" + id).then((r) => { setC(r); return r; }).catch((e) => setErr(msg(e)));
  useEffect(() => { load(); }, [id]);
  const working = !!c && (c.export_status === "queued" || c.export_status === "processing");
  usePoll(load, 1200, working, [id]);

  useEffect(() => {
    if (c?.export_status === "done") mediaUrl("export", id).then(setPreview).catch(() => {});
    else setPreview("");
  }, [c?.export_status]);

  const start = async () => {
    setBusy(true); setErr("");
    try { await api(`/clips/${id}/export`, { method: "POST" }); await load(); } catch (e) { setErr(msg(e)); } finally { setBusy(false); }
  };
  const retry = async () => {
    setBusy(true); setErr("");
    try {
      if (c.export_job?.status === "failed") await api(`/jobs/${c.export_job.id}/retry`, { method: "POST" });
      else await api(`/clips/${id}/export`, { method: "POST" });
      await load();
    } catch (e) { setErr(msg(e)); } finally { setBusy(false); }
  };
  const download = async () => {
    try {
      const u = await mediaUrl("export", id, true);
      const a = document.createElement("a");
      a.href = u; a.download = ""; document.body.appendChild(a); a.click(); a.remove();
    } catch (e) { setErr(msg(e)); }
  };

  if (!c) return err ? <ErrorBox msg={err} /> : <Spinner />;
  const job = c.export_job;
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <button aria-label="Kembali" className="min-h-12 w-12 flex items-center justify-center rounded-xl bg-surface2" onClick={() => go("/clip/" + id)}><ArrowLeft size={20} /></button>
        <h1 className="text-lg font-semibold">Ekspor</h1>
      </div>
      <ErrorBox msg={err} />

      <Card className="space-y-1 text-sm">
        <div className="font-medium break-words">{c.title || "Klip"}</div>
        <div className="text-muted">{c.aspect} · {SIZES[c.aspect]} · MP4 H.264 + AAC · tanpa watermark</div>
      </Card>

      {(c.export_status === "none" || !c.export_status) && <Btn className="w-full" disabled={busy} onClick={start}>Mulai ekspor</Btn>}

      {working && (
        <Card className="space-y-3">
          <div className="font-medium">{job?.message || "Menunggu giliran..."}</div>
          <Progress value={job?.progress || 0} />
          <div className="text-xs text-muted">{Math.round((job?.progress || 0) * 100)}% · berjalan di server, aman jika layar dikunci.</div>
        </Card>
      )}

      {c.export_status === "failed" && (
        <Card className="space-y-3">
          <div className="text-red-300">{c.export_error || "Ekspor gagal."}</div>
          <Btn onClick={retry} disabled={busy}><RefreshCw size={18} /> Coba lagi</Btn>
        </Card>
      )}

      {c.export_status === "done" && (
        <div className="space-y-3">
          {preview && <video src={preview} controls playsInline className="w-full rounded-2xl bg-black" style={{ maxHeight: "65vh" }} />}
          {c.export_note && <Card className="text-sm text-muted">{c.export_note}</Card>}
          <Btn className="w-full" onClick={download}><Download size={18} /> Unduh MP4</Btn>
          <Btn variant="ghost" className="w-full" onClick={start} disabled={busy}><RefreshCw size={18} /> Ekspor ulang</Btn>
          <div className="text-xs text-muted text-center">Hasil ekspor dihapus otomatis bersama proyeknya. Simpan ke HP sekarang.</div>
        </div>
      )}
    </div>
  );
}
