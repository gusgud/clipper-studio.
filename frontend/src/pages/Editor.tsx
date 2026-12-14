import React, { useEffect, useRef, useState } from "react";
import { ArrowLeft, Pause, Play, Save } from "lucide-react";
import { api, fmtTime, mediaUrl, msg } from "../api";
import { Btn, Card, Chips, ErrorBox, Field, Slider, Spinner, Stepper, go, inputCls } from "../ui";
import { presetName } from "./NewProject";

const SIZES: Record<string, [number, number]> = { "9:16": [1080, 1920], "16:9": [1920, 1080], "1:1": [1080, 1080] };

export default function Editor({ id }: { id: string }) {
  const [clip, setClip] = useState<any>(null);
  const [src, setSrc] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [ts, setTs] = useState(0);
  const [te, setTe] = useState(0);
  const [texts, setTexts] = useState<Record<number, string>>({});
  const [presets, setPresets] = useState<string[]>([]);
  const vref = useRef<HTMLVideoElement>(null);
  const clipRef = useRef<any>(null);

  const apply = (c: any) => { setClip(c); clipRef.current = c; setTs(c.start); setTe(c.end); setTexts({}); };

  useEffect(() => {
    (async () => {
      try {
        const [c, st] = await Promise.all([api("/clips/" + id), api("/settings")]);
        setPresets(st.presets);
        apply(c);
        setSrc(await mediaUrl("video", c.project_id));
      } catch (e) { setErr(msg(e)); }
    })();
  }, [id]);

  const patch = async (body: any) => {
    setBusy(true); setErr("");
    try {
      const c = await api("/clips/" + id, { method: "PATCH", body });
      apply(c);
      if (vref.current && ("start" in body || "end" in body)) vref.current.currentTime = c.start;
    } catch (e) { setErr(msg(e)); } finally { setBusy(false); }
  };

  const saveCaptions = async () => {
    const lines = clip.lines.filter((l: any) => texts[l.i0] !== undefined && texts[l.i0].trim() !== l.text)
      .map((l: any) => ({ i0: l.i0, i1: l.i1, text: texts[l.i0].trim() }));
    if (!lines.length) return;
    setBusy(true); setErr("");
    try {
      const c = await api(`/clips/${id}/captions`, { method: "PUT", body: { lines } });
      apply(c);
    } catch (e) { setErr(msg(e)); } finally { setBusy(false); }
  };

  const toggle = () => {
    const v = vref.current; const c = clipRef.current;
    if (!v || !c) return;
    if (v.paused) { if (v.currentTime < c.start || v.currentTime >= c.end - 0.1) v.currentTime = c.start; v.play(); } else v.pause();
  };

  if (!clip) return err ? <ErrorBox msg={err} /> : <Spinner />;

  const [W, H] = SIZES[clip.aspect];
  const ratio = W / H;
  const srcRatio = clip.source.width / clip.source.height;
  const needsCrop = Math.abs(srcRatio - ratio) >= 0.01;
  const rs = clip.resolved_style;
  const rel = now - clip.start;
  const line = clip.lines.find((l: any) => rel >= l.start - 0.05 && rel <= l.end + 0.05);
  const dirty = ts !== clip.start || te !== clip.end;
  const capDirty = Object.keys(texts).some((k) => {
    const l = clip.lines.find((x: any) => x.i0 === Number(k));
    return l && texts[Number(k)].trim() !== l.text;
  });

  const capStyle: React.CSSProperties = {
    position: "absolute", left: "4%", right: "4%", textAlign: "center", fontWeight: rs.bold ? 700 : 400,
    fontSize: `${rs.size_pct}cqh`, lineHeight: 1.15, color: rs.primary,
    textTransform: rs.uppercase ? "uppercase" : "none",
    textShadow: rs.box ? "none" : "0 0 3px #000, 0 0 3px #000, 0 0 3px #000",
    ...(rs.position === "top" ? { top: `${rs.margin_pct}%` } : rs.position === "middle" ? { top: "50%", transform: "translateY(-50%)" } : { bottom: `${rs.margin_pct}%` }),
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <button aria-label="Kembali" className="min-h-12 w-12 flex items-center justify-center rounded-xl bg-surface2" onClick={() => go("/project/" + clip.project_id)}><ArrowLeft size={20} /></button>
        <h1 className="text-lg font-semibold truncate">Edit klip</h1>
        {busy && <span className="text-xs text-muted ml-auto">Menyimpan...</span>}
      </div>
      <ErrorBox msg={err} />

      <div className="preview-box relative mx-auto overflow-hidden rounded-2xl bg-gradient-to-b from-zinc-900 to-black"
        style={{ aspectRatio: String(ratio), width: `min(100%, ${60 * ratio}vh)` }}>
        <video ref={vref} src={src || undefined} playsInline preload="metadata" className="absolute inset-0 h-full w-full"
          style={{ objectFit: clip.blur_bg ? "contain" : "cover", objectPosition: `${(clip.crop_x ?? 0.5) * 100}% 50%` }}
          onLoadedMetadata={() => { if (vref.current) vref.current.currentTime = clipRef.current.start; }}
          onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)}
          onTimeUpdate={(e) => {
            const v = e.currentTarget; const c = clipRef.current;
            setNow(v.currentTime);
            if (c && v.currentTime >= c.end) { v.currentTime = c.start; }
          }} />
        {line && clip.subtitles !== false && <div style={capStyle}><span style={rs.box ? { background: "rgba(0,0,0,.6)", padding: "0.1em 0.35em", borderRadius: "0.2em" } : undefined}>{line.text}</span></div>}
      </div>
      <div className="flex items-center gap-3">
        <Btn variant="ghost" className="w-14 px-0" onClick={toggle} aria-label={playing ? "Jeda" : "Putar"}>{playing ? <Pause size={22} /> : <Play size={22} />}</Btn>
        <div className="flex-1">
          <input type="range" min={clip.start} max={clip.end} step={0.05} value={Math.min(Math.max(now, clip.start), clip.end)}
            onChange={(e) => { if (vref.current) vref.current.currentTime = parseFloat(e.target.value); }} />
          <div className="text-xs text-muted flex justify-between"><span>{fmtTime(Math.max(rel, 0))}</span><span>{fmtTime(clip.end - clip.start)}</span></div>
        </div>
      </div>
      <p className="text-xs text-muted">Pratinjau ini hanya perkiraan. Hasil akhir dirender FFmpeg (termasuk highlight kata, blur background, dan pelacakan wajah).</p>

      <Card className="space-y-3">
        <div className="font-medium">Potong (trim)</div>
        <Field group label="Mulai (detik)"><Stepper value={ts} onChange={setTs} max={te - 1} /></Field>
        <Btn variant="ghost" className="w-full" onClick={() => vref.current && setTs(Math.round(vref.current.currentTime * 10) / 10)}>Mulai = posisi video sekarang</Btn>
        <Field group label="Selesai (detik)"><Stepper value={te} onChange={setTe} min={ts + 1} max={clip.source.duration} /></Field>
        <Btn variant="ghost" className="w-full" onClick={() => vref.current && setTe(Math.round(vref.current.currentTime * 10) / 10)}>Selesai = posisi video sekarang</Btn>
        <div className="text-xs text-muted">Durasi: {(te - ts).toFixed(1)} dtk (maks 180)</div>
        <Btn disabled={!dirty || busy} onClick={() => patch({ start: ts, end: te })}><Save size={18} /> Simpan potongan</Btn>
      </Card>

      <Card className="space-y-4">
        <div className="font-medium">Rasio dan crop</div>
        <Chips value={clip.aspect} onChange={(v) => patch({ aspect: v })} options={["9:16", "1:1", "16:9"].map((a) => ({ v: a, t: a }))} />
        {needsCrop && (
          <>
            <label className="flex items-center gap-3 min-h-12">
              <input type="checkbox" className="h-6 w-6 accent-zinc-400" checked={clip.blur_bg} onChange={(e) => patch({ blur_bg: e.target.checked })} />
              <span>Background blur (tanpa crop)</span>
            </label>
            {!clip.blur_bg && (
              <>
                <Chips value={clip.crop_x === null ? "auto" : "manual"} onChange={(v) => v === "auto" ? patch({ auto_crop: true }) : patch({ crop_x: 0.5 })}
                  options={[{ v: "auto", t: "Otomatis (wajah)" }, { v: "manual", t: "Manual" }]} />
                {clip.crop_x !== null && (
                  <Field label="Posisi crop (kiri ke kanan)">
                    <Slider min={0} max={100} step={1} value={Math.round(clip.crop_x * 100)} onCommit={(v) => patch({ crop_x: v / 100 })} />
                  </Field>
                )}
                {clip.crop_x === null && <div className="text-xs text-muted">Deteksi wajah memakai satu subjek utama. Jika wajah tidak ditemukan, crop di tengah. Hasilnya dilaporkan saat ekspor.</div>}
              </>
            )}
          </>
        )}
      </Card>

      <Card className="space-y-4">
        <div className="font-medium">Gaya caption</div>
        <select className={inputCls} value={clip.preset} onChange={(e) => patch({ preset: e.target.value, style: {} })}>
          {presets.map((p) => <option key={p} value={p}>{presetName(p)}</option>)}
        </select>
        <Field label={`Ukuran font (${rs.size_pct.toFixed(1)})`}><Slider min={2} max={10} step={0.2} value={rs.size_pct} onCommit={(v) => patch({ style: { ...clip.style, size_pct: v } })} /></Field>
        <Field label="Kata per baris"><Slider min={1} max={8} step={1} value={rs.words_per_line} onCommit={(v) => patch({ style: { ...clip.style, words_per_line: v } })} /></Field>
        <Field group label="Posisi"><Chips value={rs.position} onChange={(v) => patch({ style: { ...clip.style, position: v } })} options={[{ v: "top", t: "Atas" }, { v: "middle", t: "Tengah" }, { v: "bottom", t: "Bawah" }]} /></Field>
        <Field label="Jarak dari tepi"><Slider min={2} max={30} step={1} value={rs.margin_pct} onCommit={(v) => patch({ style: { ...clip.style, margin_pct: v } })} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Warna teks"><input type="color" className="h-12 w-full rounded-xl bg-surface2" defaultValue={rs.primary} key={"p" + rs.primary} onBlur={(e) => e.target.value !== rs.primary && patch({ style: { ...clip.style, primary: e.target.value } })} /></Field>
          <Field label="Warna highlight"><input type="color" className="h-12 w-full rounded-xl bg-surface2" defaultValue={rs.highlight} key={"h" + rs.highlight} onBlur={(e) => e.target.value !== rs.highlight && patch({ style: { ...clip.style, highlight: e.target.value } })} /></Field>
        </div>
        <Field label="Warna outline"><input type="color" className="h-12 w-full rounded-xl bg-surface2" defaultValue={rs.outline} key={"o" + rs.outline} onBlur={(e) => e.target.value !== rs.outline && patch({ style: { ...clip.style, outline: e.target.value } })} /></Field>
        <Field label={`Tebal outline (${rs.outline_w.toFixed(1)})`}><Slider min={0} max={8} step={0.5} value={rs.outline_w} onCommit={(v) => patch({ style: { ...clip.style, outline_w: v } })} /></Field>
        <Field label={`Bayangan (${rs.shadow.toFixed(1)})`}><Slider min={0} max={6} step={0.5} value={rs.shadow} onCommit={(v) => patch({ style: { ...clip.style, shadow: v } })} /></Field>
        <Field group label="Mode highlight"><Chips value={rs.mode} onChange={(v) => patch({ style: { ...clip.style, mode: v } })} options={[{ v: "none", t: "Tanpa" }, { v: "word", t: "Kata aktif" }, { v: "karaoke", t: "Karaoke" }]} /></Field>
      </Card>

      <Card className="space-y-3">
        <div className="font-medium">Teks subtitle</div>
        {clip.lines.length === 0 && <div className="text-sm text-muted">Tidak ada ucapan terdeteksi di rentang ini.</div>}
        {clip.lines.map((l: any) => (
          <div key={l.i0} className="space-y-1">
            <div className="text-xs text-muted">{fmtTime(l.start)} – {fmtTime(l.end)}</div>
            <textarea rows={2} className={inputCls + " py-3"} value={texts[l.i0] ?? l.text} onChange={(e) => setTexts({ ...texts, [l.i0]: e.target.value })} />
          </div>
        ))}
        {clip.lines.length > 0 && <Btn disabled={!capDirty || busy} onClick={saveCaptions}><Save size={18} /> Simpan subtitle</Btn>}
        <div className="text-xs text-muted">Jika jumlah kata berubah, kata baru dibagi rata pada rentang waktu baris itu.</div>
      </Card>

      <Card className="space-y-3">
        <label className="flex items-center gap-3 min-h-12">
          <input type="checkbox" className="h-6 w-6 accent-zinc-400" checked={clip.subtitles !== false} onChange={(e) => patch({ subtitles: e.target.checked })} />
          <span>Tampilkan subtitle di hasil ekspor</span>
        </label>
        <label className="flex items-center gap-3 min-h-12">
          <input type="checkbox" className="h-6 w-6 accent-zinc-400" checked={clip.normalize} onChange={(e) => patch({ normalize: e.target.checked })} />
          <span>Normalisasi volume audio</span>
        </label>
        <Field label="Judul klip (untuk nama file)"><input className={inputCls} defaultValue={clip.title || ""} key={clip.title} maxLength={120} onBlur={(e) => e.target.value !== (clip.title || "") && patch({ title: e.target.value })} /></Field>
      </Card>

      <Btn className="w-full" disabled={busy || dirty || capDirty} onClick={() => go("/export/" + id)}>Lanjut ke ekspor</Btn>
      {(dirty || capDirty) && <div className="text-xs text-amber-300 text-center">Simpan perubahan potongan/subtitle dulu.</div>}
    </div>
  );
}
