import React, { useEffect, useRef, useState } from "react";
import { ArrowUpRight, FileVideo, Search, Scissors, Youtube } from "lucide-react";
import { api, fmtTime, msg, uploadFile } from "../api";
import { Btn, Card, Chips, ErrorBox, Field, Progress, Spinner, StatusBadge, go, inputCls, usePoll } from "../ui";

type Options = { language: string; clip_seconds: number; max_clips: number; aspect: string; preset: string; blur_bg: boolean; whisper_model: string; brief: string };
const defaults: Options = { language: "auto", clip_seconds: 30, max_clips: 8, aspect: "9:16", preset: "classic_white", blur_bg: false, whisper_model: "base", brief: "" };

function youtubeAt(url: string, seconds: number): string | null {
  try {
    const u = new URL(url);
    const host = u.hostname.replace(/^www\./, "").toLowerCase();
    if (host === "youtu.be") return `https://youtu.be/${u.pathname.replace(/^\//, "")}?t=${Math.floor(seconds)}`;
    if (host === "youtube.com" || host === "m.youtube.com" || host === "music.youtube.com") {
      const id = u.searchParams.get("v");
      if (id) return `https://www.youtube.com/watch?v=${encodeURIComponent(id)}&t=${Math.floor(seconds)}s`;
      if (u.pathname.startsWith("/shorts/")) return `https://www.youtube.com${u.pathname}?t=${Math.floor(seconds)}s`;
    }
  } catch {}
  return null;
}

export default function Finder() {
  const [source, setSource] = useState<"upload" | "url">("upload");
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [opts, setOpts] = useState<Options>(defaults);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [progressInfo, setProgressInfo] = useState("");
  const [error, setError] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const start = async () => {
    setBusy(true); setError(""); setProgress(0);
    try {
      let project: any;
      if (source === "upload") {
        if (!file) throw new Error("Pilih video terlebih dahulu.");
        const ac = new AbortController(); abortRef.current = ac;
        project = await uploadFile(file, opts, (f, info) => { setProgress(f); setProgressInfo(info); }, ac.signal);
      } else {
        if (!url.trim()) throw new Error("Masukkan URL video terlebih dahulu.");
        project = await api("/projects/url", { method: "POST", body: { url: url.trim(), ...opts } });
      }
      go("/finder/" + project.id);
    } catch (e: any) {
      setError(e?.name === "AbortError" ? "Upload dibatalkan." : msg(e));
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="space-y-2">
        <div className="inline-flex items-center gap-2 text-zinc-300 text-sm"><Search size={16} /> STANDALONE TOOL</div>
        <h1 className="text-2xl font-semibold">AI Finder</h1>
        <p className="text-sm text-muted">Temukan bagian video yang berpotensi jadi klip. Hasilnya bisa dibuka di YouTube atau diteruskan ke Video Clipper.</p>
      </div>
      <Card className="space-y-4">
        <Field label="Sumber video" group>
          <Chips value={source} onChange={setSource} options={[{v:"upload",t:"Upload video"},{v:"url",t:"Link video"}]} />
        </Field>
        {source === "upload" ? <>
          <input ref={inputRef} type="file" accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm" className="hidden" onChange={e => setFile(e.target.files?.[0] || null)} />
          <button type="button" disabled={busy} onClick={() => inputRef.current?.click()} className="w-full min-h-28 rounded-2xl border-2 border-dashed border-surface2 p-4 text-center">
            <FileVideo className="mx-auto mb-2 text-accent" size={28} />
            <div className="font-medium break-all">{file ? file.name : "Pilih video dari perangkat"}</div>
            <div className="text-xs text-muted mt-1">MP4, MOV, WEBM · batas sesuai konfigurasi server</div>
          </button>
        </> : <Field label="URL video" hint="Link publik yang didukung yt-dlp. YouTube bisa menolak akses dari IP cloud.">
          <input className={inputCls} type="url" inputMode="url" autoCapitalize="none" placeholder="https://youtube.com/watch?v=..." value={url} onChange={e => setUrl(e.target.value)} />
        </Field>}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Durasi momen"><select className={inputCls} value={opts.clip_seconds} onChange={e => setOpts({...opts,clip_seconds:Number(e.target.value)})}>{[15,30,45,60,90,120].map(n=><option key={n} value={n}>{n} detik</option>)}</select></Field>
          <Field label="Maks. momen"><select className={inputCls} value={opts.max_clips} onChange={e => setOpts({...opts,max_clips:Number(e.target.value)})}>{[3,5,8].map(n=><option key={n} value={n}>{n} momen</option>)}</select></Field>
        </div>
        <Field label="Bahasa transkrip" group><Chips value={opts.language} onChange={v=>setOpts({...opts,language:v})} options={[{v:"auto",t:"Otomatis"},{v:"id",t:"Indonesia"},{v:"en",t:"English"}]} /></Field>
        <Field label="Model transkripsi" group><Chips value={opts.whisper_model} onChange={v=>setOpts({...opts,whisper_model:v})} options={[{v:"tiny",t:"Tiny · cepat"},{v:"base",t:"Base · seimbang"},{v:"small",t:"Small · lebih akurat"}]} /></Field>
        <Field label="Campaign brief (opsional)" hint="Tulis kata kunci atau frasa penting. Tanda kutip untuk frasa persis. Awali larangan dengan 'jangan' atau 'hindari'. Bagian yang butuh makna atau visual (sentimen, proporsi gameplay, gaya editing) tidak bisa dinilai dari transkrip dan akan ditandai.">
          <textarea className={inputCls + " py-3"} rows={5} maxLength={4000} value={opts.brief} onChange={e => setOpts({...opts, brief: e.target.value})} placeholder={'Contoh:\nFokus: "nama produk", reaksi seru\nHook kuat di awal: pertanyaan\nJangan ada spoiler'} />
        </Field>
        {busy && source === "upload" && <div className="space-y-2"><Progress value={progress}/><p className="text-xs text-muted text-center">Upload {Math.round(progress*100)}% {progressInfo ? `· ${progressInfo}` : ""}</p>{progress < 1 && <Btn variant="ghost" onClick={()=>abortRef.current?.abort()}>Batalkan upload</Btn>}</div>}
        <ErrorBox msg={error}/>
        <Btn className="w-full" disabled={busy || (source === "upload" ? !file : !url.trim())} onClick={start}><Search size={18}/>{busy ? "Memulai analisis..." : "Cari momen terbaik"}</Btn>
      </Card>
      <p className="text-xs text-muted">Analisis memakai transkripsi lokal dan pemeringkatan heuristik yang sudah ada di Clipper Studio. Ringkasan dibuat dari kalimat transkrip; bukan penilaian viralitas yang dijamin.</p>
    </div>
  );
}

export function FinderResults({ id }: { id: string }) {
  const [project, setProject] = useState<any>(null);
  const [error, setError] = useState("");
  const load = () => api("/projects/" + id).then(r => { setProject(r); return r; }).catch(e => setError(msg(e)));
  useEffect(() => { load(); }, [id]);
  const active = !!project && ["queued","processing"].includes(project.status);
  usePoll(load, 1600, active, [id]);
  if (!project) return error ? <ErrorBox msg={error}/> : <Spinner/>;
  const job = project.job || {};
  const ytSource = project.source_type === "url" && typeof project.source_url === "string";
  return <div className="space-y-4">
    <div className="flex items-start justify-between gap-3"><div><div className="text-sm text-zinc-300 mb-1">AI FINDER / HASIL</div><h1 className="text-xl font-semibold break-all">{project.title || "Analisis video"}</h1></div><StatusBadge status={project.status}/></div>
    <ErrorBox msg={error}/>
    {active && <Card className="space-y-3"><div className="font-medium">{job.message || "Menunggu proses..."}</div><Progress value={job.progress || 0}/><p className="text-xs text-muted">Transkripsi video berjalan di server. Video panjang dapat membutuhkan waktu lebih lama pada CPU gratis.</p></Card>}
    {project.status === "failed" && <Card className="space-y-2"><div className="text-red-300">{project.error || "Analisis gagal."}</div><Btn variant="ghost" onClick={()=>go("/finder")}>Coba sumber lain</Btn></Card>}
    {project.status === "ready" && <BriefPanel project={project} onDone={load} />}
    {project.status === "ready" && <>
      <div className="flex items-center justify-between"><h2 className="font-semibold">Momen ditemukan</h2><span className="text-sm text-muted">{project.clips?.length || 0} hasil</span></div>
      {!project.clips?.length && <Card className="text-sm text-muted">Belum ada momen yang cukup kuat terdeteksi dari transkrip ini.</Card>}
      {(project.clips || []).map((clip: any, i: number) => {
        const yt = ytSource ? youtubeAt(project.source_url, clip.start) : null;
        return <Card key={clip.id} className="space-y-3">
          <div className="flex items-start justify-between gap-3"><div className="min-w-0"><div className="text-xs text-zinc-300">MOMEN {String(i+1).padStart(2,"0")}</div><h3 className="font-semibold mt-1 break-words">{clip.title || "Momen menarik"}</h3></div><div className="shrink-0 text-right"><div className="text-lg font-semibold tabular-nums">{Math.round(clip.score)}</div><div className="text-[10px] text-muted">SKOR</div></div></div>
          <div className="text-sm text-muted">{fmtTime(clip.start)} – {fmtTime(clip.end)} · {Math.round(clip.end-clip.start)} detik</div>
          <div className="space-y-1"><div className="text-xs font-medium text-muted">ALASAN DIPILIH</div><p className="text-sm">{(clip.reasons || []).join(" · ") || "Ritme dan struktur ucapan terdeteksi cocok untuk klip."}</p></div>
          <div className="space-y-1"><div className="text-xs font-medium text-muted">RINGKASAN TRANSKRIP</div><p className="text-sm text-muted leading-relaxed">{clip.summary || "Ringkasan tidak tersedia."}</p></div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
            {yt ? <a href={yt} target="_blank" rel="noreferrer" className="min-h-12 rounded-xl bg-surface2 flex items-center justify-center gap-2 text-sm font-medium"><Youtube size={17}/> Buka di YouTube <ArrowUpRight size={15}/></a> : <div className="min-h-12 rounded-xl bg-surface2 flex items-center justify-center text-xs text-muted">Sumber video lokal</div>}
            <Btn onClick={()=>go("/clip/"+clip.id)}><Scissors size={17}/> Kirim ke Video Clipper</Btn>
          </div>
        </Card>;
      })}
    </>}
    <Btn variant="ghost" className="w-full" onClick={()=>go("/finder")}>Cari video lain</Btn>
  </div>;
}

function BriefPanel({ project, onDone }: { project: any; onDone: () => void }) {
  const info = project.options?.brief_info;
  const [text, setText] = useState<string>(project.options?.brief || "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const rerun = async () => {
    setBusy(true); setErr("");
    try {
      await api(`/projects/${project.id}/redetect`, { method: "POST", body: {
        clip_seconds: project.options?.clip_seconds || 30, max_clips: project.options?.max_clips || 8, brief: text } });
      onDone();
    } catch (e: any) { setErr(msg(e)); } finally { setBusy(false); }
  };
  const list = (label: string, items?: string[]) => items?.length ? <div className="text-sm"><span className="text-muted">{label}: </span>{items.join(", ")}</div> : null;
  return <Card className="space-y-3">
    <div className="font-medium">Campaign brief</div>
    {info && <div className="space-y-1">
      {list("Fokus", info.focus)}{list("Prioritas", info.priority)}{list("Hook", info.hook)}{list("Larangan", info.avoid)}
      <div className="text-xs text-muted">{info.matched_clips} dari {info.total_clips} momen cocok dengan kriteria kata kunci brief.{info.matched_clips === 0 && info.total_clips > 0 ? " Tidak ada yang cocok, jadi urutan sama seperti tanpa brief." : ""}</div>
      {info.not_assessed?.length > 0 && <div className="text-xs text-muted pt-1">Tidak dinilai dari transkrip: {info.not_assessed.join(" | ")}</div>}
    </div>}
    <Field label="Ubah brief lalu analisis ulang (tanpa transkripsi ulang)">
      <textarea className={inputCls + " py-3"} rows={4} maxLength={4000} value={text} onChange={e => setText(e.target.value)} placeholder="Kosongkan untuk analisis tanpa brief" />
    </Field>
    <ErrorBox msg={err} />
    <Btn variant="ghost" className="w-full" disabled={busy} onClick={rerun}>{busy ? "Memproses..." : "Analisis ulang dengan brief ini"}</Btn>
  </Card>;
}
