import React, { useEffect, useState } from "react";
import { LogOut } from "lucide-react";
import { api, msg, setToken } from "../api";
import { Btn, Card, Chips, ErrorBox, Field, Spinner, inputCls } from "../ui";
import { presetName } from "./NewProject";

export default function Settings() {
  const [d, setD] = useState<any>(null);
  const [s, setS] = useState<any>(null);
  const [err, setErr] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => { api("/settings").then((r) => { setD(r); setS(r.settings); }).catch((e) => setErr(msg(e))); }, []);
  if (!s) return err ? <ErrorBox msg={err} /> : <Spinner />;
  const set = (k: string, v: any) => { setS({ ...s, [k]: v }); setSaved(false); };

  const save = async () => {
    setErr("");
    try { const r = await api("/settings", { method: "PUT", body: s }); setS(r.settings); setSaved(true); } catch (e) { setErr(msg(e)); }
  };

  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-semibold">Pengaturan</h1>
      <Card className="space-y-5">
        <div className="font-medium">Default proyek baru</div>
        <Field label="Durasi klip (detik)"><input className={inputCls} type="number" min={10} max={180} value={s.clip_seconds} onChange={(e) => set("clip_seconds", parseInt(e.target.value) || 30)} /></Field>
        <Field label="Jumlah klip maksimal"><input className={inputCls} type="number" min={1} max={20} value={s.max_clips} onChange={(e) => set("max_clips", parseInt(e.target.value) || 1)} /></Field>
        <Field group label="Bahasa"><Chips value={s.language} onChange={(v) => set("language", v)} options={[{ v: "auto", t: "Otomatis" }, { v: "id", t: "Indonesia" }, { v: "en", t: "English" }]} /></Field>
        <Field group label="Rasio"><Chips value={s.aspect} onChange={(v) => set("aspect", v)} options={d.aspects.map((a: string) => ({ v: a, t: a }))} /></Field>
        <Field label="Gaya caption">
          <select className={inputCls} value={s.preset} onChange={(e) => set("preset", e.target.value)}>
            {d.presets.map((p: string) => <option key={p} value={p}>{presetName(p)}</option>)}
          </select>
        </Field>
        <Field group label="Model Whisper" hint="Model besar butuh lebih banyak RAM. Di Codespaces gratis, mulai dari tiny atau base.">
          <Chips value={s.whisper_model} onChange={(v) => set("whisper_model", v)} options={d.models.map((m: string) => ({ v: m, t: m }))} />
        </Field>
        <label className="flex items-center gap-3 min-h-12"><input type="checkbox" className="h-6 w-6 accent-violet-500" checked={s.blur_bg} onChange={(e) => set("blur_bg", e.target.checked)} /><span>Background blur sebagai default</span></label>
        <ErrorBox msg={err} />
        <Btn className="w-full" onClick={save}>{saved ? "Tersimpan ✓" : "Simpan"}</Btn>
      </Card>
      <Card className="text-sm text-muted space-y-2">
        <div>Tidak ada API berbayar dan tidak ada kunci API yang disimpan. Transkripsi berjalan lokal di server dengan faster-whisper.</div>
        <div>Tidak ada watermark pada hasil ekspor. Lisensi software tidak memberi hak atas video sumber: pastikan Anda berhak memakainya.</div>
      </Card>
      <Btn variant="ghost" className="w-full" onClick={() => { setToken(""); location.hash = "/"; location.reload(); }}><LogOut size={18} /> Keluar</Btn>
    </div>
  );
}
