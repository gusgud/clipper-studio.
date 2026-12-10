import React, { useEffect, useRef, useState } from "react";
import { Link2, Upload } from "lucide-react";
import { api, msg, uploadFile } from "../api";
import { Btn, Card, Chips, ErrorBox, Field, Progress, go, inputCls } from "../ui";

type Opts = { language: string; clip_seconds: number; max_clips: number; aspect: string; preset: string; blur_bg: boolean; whisper_model: string };
const PRESET_NAMES: Record<string, string> = {
  classic_white: "Classic White", bold_yellow: "Bold Yellow", modern_minimal: "Modern Minimal",
  karaoke: "Karaoke", tiktok: "TikTok Style", podcast: "Podcast Style",
};
export const presetName = (k: string) => PRESET_NAMES[k] || k;

export function NewProject() {
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Proyek baru</h1>
      <button className="w-full text-left" onClick={() => go("/new/upload")}>
        <Card className="flex items-center gap-4"><Upload className="text-accent shrink-0" size={28} />
          <div><div className="font-medium">Upload video</div><div className="text-sm text-muted">MP4, MOV, atau WEBM dari HP Anda</div></div></Card>
      </button>
      <button className="w-full text-left" onClick={() => go("/new/url")}>
        <Card className="flex items-center gap-4"><Link2 className="text-accent shrink-0" size={28} />
          <div><div className="font-medium">Impor dari link</div><div className="text-sm text-muted">YouTube dan situs lain yang didukung yt-dlp</div></div></Card>
      </button>
      <p className="text-xs text-muted">Hanya proses video milik Anda atau yang Anda punya izinnya.</p>
    </div>
  );
}

function OptionsForm({ o, setO, models, presets, aspects }: { o: Opts; setO: (o: Opts) => void; models: string[]; presets: string[]; aspects: string[] }) {
  const set = (k: keyof Opts, v: any) => setO({ ...o, [k]: v });
  const custom = ![15, 30, 45, 60].includes(o.clip_seconds);
  return (
    <div className="space-y-5">
      <Field group label="Durasi klip">
        <Chips value={custom ? -1 : o.clip_seconds} onChange={(v) => set("clip_seconds", v === -1 ? 90 : v)}
          options={[{ v: 15, t: "15 dtk" }, { v: 30, t: "30 dtk" }, { v: 45, t: "45 dtk" }, { v: 60, t: "60 dtk" }, { v: -1, t: "Custom" }]} />
        {custom && <input className={inputCls + " mt-2"} type="number" min={10} max={180} value={o.clip_seconds} onChange={(e) => set("clip_seconds", parseInt(e.target.value) || 30)} />}
      </Field>
      <Field label="Jumlah klip maksimal"><input className={inputCls} type="number" min={1} max={20} value={o.max_clips} onChange={(e) => set("max_clips", parseInt(e.target.value) || 1)} /></Field>
      <Field group label="Bahasa ucapan"><Chips value={o.language} onChange={(v) => set("language", v)} options={[{ v: "auto", t: "Otomatis" }, { v: "id", t: "Indonesia" }, { v: "en", t: "English" }]} /></Field>
      <Field group label="Rasio"><Chips value={o.aspect} onChange={(v) => set("aspect", v)} options={aspects.map((a) => ({ v: a, t: a }))} /></Field>
      <Field label="Gaya caption">
        <select className={inputCls} value={o.preset} onChange={(e) => set("preset", e.target.value)}>
          {presets.map((p) => <option key={p} value={p}>{presetName(p)}</option>)}
        </select>
      </Field>
      <Field group label="Kualitas transkripsi" hint="Lebih besar = lebih akurat tapi lebih lambat dan butuh RAM lebih banyak. 'base' cocok untuk mulai.">
        <Chips value={o.whisper_model} onChange={(v) => set("whisper_model", v)} options={models.map((m) => ({ v: m, t: m }))} />
      </Field>
      <label className="flex items-center gap-3 min-h-12">
        <input type="checkbox" className="h-6 w-6 accent-violet-500" checked={o.blur_bg} onChange={(e) => set("blur_bg", e.target.checked)} />
        <span>Background blur (video utuh di depan, bukan di-crop)</span>
      </label>
    </div>
  );
}

function useDefaults() {
  const [o, setO] = useState<Opts | null>(null);
  const [meta, setMeta] = useState<any>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    api("/settings").then((r) => { setO(r.settings); setMeta(r); }).catch((e) => setErr(msg(e)));
  }, []);
  return { o, setO, meta, err };
}

export function UploadPage() {
  const { o, setO, meta, err: loadErr } = useDefaults();
  const [file, setFile] = useState<File | null>(null);
  const [pct, setPct] = useState(0);
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const abort = useRef<AbortController | null>(null);

  const submit = async () => {
    if (!file || !o) return;
    setBusy(true); setErr(""); setPct(0); setInfo("");
    const ac = new AbortController();
    abort.current = ac;
    try {
      const p = await uploadFile(file, o, (f, i) => { setPct(f); setInfo(i); }, ac.signal);
      go("/project/" + p.id);
    } catch (e: any) {
      setErr(e?.name === "AbortError" ? "Upload dibatalkan." : msg(e));
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-semibold">Upload video</h1>
      <input ref={input} type="file" accept="video/*,.mp4,.mov,.webm" className="hidden"
        onChange={(e) => { setFile(e.target.files?.[0] || null); setErr(""); }} />
      <button type="button" onClick={() => input.current?.click()} disabled={busy}
        className="w-full rounded-2xl border-2 border-dashed border-surface2 bg-surface p-8 text-center min-h-40">
        <Upload className="mx-auto text-accent mb-2" size={32} />
        {file ? <><div className="font-medium break-all">{file.name}</div><div className="text-sm text-muted">{(file.size / 1048576).toFixed(1)} MB. Ketuk untuk ganti.</div></>
          : <div className="font-medium">Ketuk untuk memilih video</div>}
      </button>
      <ErrorBox msg={loadErr} />
      {o && meta && <OptionsForm o={o} setO={setO} models={meta.models} presets={meta.presets} aspects={meta.aspects} />}
      {busy && (
        <div className="space-y-2">
          <Progress value={pct} />
          <div className="text-sm text-muted text-center">
            {pct < 1 ? `Mengunggah ${Math.round(pct * 100)}%` : "Menyimpan dan memeriksa video..."}{info ? ` · ${info}` : ""}
          </div>
          {pct < 1 && <Btn variant="ghost" className="w-full" onClick={() => abort.current?.abort()}>Batalkan upload</Btn>}
        </div>
      )}
      <ErrorBox msg={err} />
      <Btn className="w-full" disabled={!file || !o || busy} onClick={submit}>{busy ? "Mengunggah..." : "Upload dan analisis"}</Btn>
    </div>
  );
}

export function UrlPage() {
  const { o, setO, meta, err: loadErr } = useDefaults();
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!o) return;
    setBusy(true); setErr("");
    try {
      const p = await api("/projects/url", { method: "POST", body: { url: url.trim(), ...o } });
      go("/project/" + p.id);
    } catch (x) { setErr(msg(x)); setBusy(false); }
  };

  return (
    <form onSubmit={submit} className="space-y-5">
      <h1 className="text-2xl font-semibold">Impor dari link</h1>
      <Field label="URL video publik" hint="YouTube sering memblokir server cloud. Kalau gagal, unduh videonya ke HP lalu gunakan Upload.">
        <input className={inputCls} type="url" inputMode="url" placeholder="https://..." value={url} onChange={(e) => setUrl(e.target.value)} required autoCapitalize="none" />
      </Field>
      <ErrorBox msg={loadErr} />
      {o && meta && <OptionsForm o={o} setO={setO} models={meta.models} presets={meta.presets} aspects={meta.aspects} />}
      <ErrorBox msg={err} />
      <Btn type="submit" className="w-full" disabled={!url || !o || busy}>{busy ? "Memeriksa link..." : "Impor dan analisis"}</Btn>
    </form>
  );
}
