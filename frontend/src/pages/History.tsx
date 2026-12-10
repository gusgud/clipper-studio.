import React, { useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import { api, fmtDate, msg } from "../api";
import { Card, ErrorBox, Spinner, StatusBadge, go } from "../ui";

export default function History() {
  const [list, setList] = useState<any[] | null>(null);
  const [err, setErr] = useState("");
  const load = () => api("/projects").then((r) => setList(r.projects)).catch((e) => setErr(msg(e)));
  useEffect(() => { load(); }, []);

  const remove = async (id: string) => {
    if (!confirm("Hapus proyek ini beserta file-nya?")) return;
    try { await api("/projects/" + id, { method: "DELETE" }); await load(); } catch (e) { setErr(msg(e)); }
  };

  if (!list) return err ? <ErrorBox msg={err} /> : <Spinner />;
  return (
    <div className="space-y-3">
      <h1 className="text-2xl font-semibold">Riwayat proyek</h1>
      <ErrorBox msg={err} />
      {list.length === 0 && <Card className="text-sm text-muted">Belum ada proyek.</Card>}
      {list.map((p) => (
        <Card key={p.id} className="flex items-center gap-2">
          <button className="flex-1 min-w-0 text-left" onClick={() => go("/project/" + p.id)}>
            <div className="truncate font-medium">{p.title || "Tanpa judul"}</div>
            <div className="text-xs text-muted">{fmtDate(p.created_at)} · {p.clips.length} klip · {p.source_type === "url" ? "link" : "upload"}</div>
          </button>
          <StatusBadge status={p.status} />
          <button aria-label="Hapus" className="min-h-12 w-12 flex items-center justify-center text-muted" onClick={() => remove(p.id)}><Trash2 size={20} /></button>
        </Card>
      ))}
    </div>
  );
}
