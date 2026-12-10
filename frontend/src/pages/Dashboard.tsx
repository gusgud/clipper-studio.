import React, { useEffect, useState } from "react";
import { FolderOpen, Film, Cpu, Download, PlusCircle } from "lucide-react";
import { api, fmtDate, msg } from "../api";
import { Btn, Card, ErrorBox, Spinner, StatusBadge, go, usePoll } from "../ui";

export default function Dashboard() {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState("");
  const load = () => api("/dashboard").then(setD).catch((e) => setErr(msg(e)));
  useEffect(() => { load(); }, []);
  usePoll(load, 4000, !!d && d.stats.active_jobs > 0);

  if (err) return <ErrorBox msg={err} />;
  if (!d) return <Spinner />;
  const stats = [
    { l: "Total proyek", v: d.stats.projects, i: FolderOpen },
    { l: "Klip dibuat", v: d.stats.clips, i: Film },
    { l: "Job berjalan", v: d.stats.active_jobs, i: Cpu },
    { l: "Hasil ekspor", v: d.stats.exports, i: Download },
  ];
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-semibold">Beranda</h1>
      <div className="grid grid-cols-2 gap-3">
        {stats.map(({ l, v, i: Icon }) => (
          <Card key={l}><Icon size={20} className="text-accent mb-2" /><div className="text-3xl font-semibold">{v}</div><div className="text-sm text-muted">{l}</div></Card>
        ))}
      </div>
      <Btn className="w-full" onClick={() => go("/new")}><PlusCircle size={20} /> Proyek baru</Btn>
      <section className="space-y-2">
        <h2 className="font-medium">Proyek terbaru</h2>
        {d.recent.length === 0 && <Card className="text-muted text-sm">Belum ada proyek. Mulai dengan mengunggah video atau menempel link.</Card>}
        {d.recent.map((p: any) => (
          <button key={p.id} onClick={() => go("/project/" + p.id)} className="w-full text-left">
            <Card className="flex items-center justify-between gap-3">
              <div className="min-w-0"><div className="truncate font-medium">{p.title || "Tanpa judul"}</div><div className="text-xs text-muted">{fmtDate(p.created_at)}</div></div>
              <StatusBadge status={p.status} />
            </Card>
          </button>
        ))}
      </section>
      <Card className="text-xs text-muted space-y-1">
        <div>Batas server: upload {d.limits.max_upload_mb} MB, video {d.limits.max_video_minutes} menit, maks {d.limits.max_clips} klip per proyek.</div>
        <div>File dihapus otomatis setelah {d.limits.retention_days} hari. Unduh hasil ekspor segera.</div>
        <div>Hanya proses video milik Anda atau yang Anda punya izinnya.</div>
      </Card>
    </div>
  );
}
