#!/usr/bin/env python3
"""Tambahkan fitur opsional Campaign Brief ke AI Finder (perubahan minimal, aman).

Semua titik ubah diperiksa DULU; jika ada yang tidak cocok, tidak ada file yang diubah.
Aman dijalankan ulang. Pemakaian: python3 scripts/patch_campaign_brief.py <folder-repo> [--check]
"""
import os
import re
import sys

PIPELINE_BLOCK = '''{i}brief_text = str(opts.get("brief") or "").strip()      # opsional: tanpa brief, jalurnya persis seperti dulu
{i}parsed_brief, scorer = None, None
{i}if brief_text:
{i}    from . import brief as brief_mod
{i}    parsed_brief = brief_mod.parse_brief(brief_text)
{i}    scorer = None if parsed_brief.empty() else brief_mod.make_scorer(parsed_brief, tr["segments"])
{i}cands = detect.detect_clips(tr["segments"], target=target,
{i}                            max_clips=min(int(opts.get("max_clips", 5)), cfg.max_clips), score_adjust=scorer)
{i}if parsed_brief is not None or "brief_info" in opts:
{i}    new_opts = {{k: v for k, v in opts.items() if k != "brief_info"}}
{i}    if parsed_brief is not None:
{i}        new_opts["brief_info"] = brief_mod.application_info(parsed_brief, cands)
{i}    db.update_project(pid, options=new_opts)
'''

REDETECT_BLOCK = '''    if body.brief is not None:   # None = biarkan brief lama; "" = hapus brief
        new_brief = body.brief.strip()[:4000]
        opts = {k: v for k, v in opts.items() if k != "brief"}
        if new_brief:
            opts["brief"] = new_brief
'''

CLEAN_BLOCK = '''{i}out = {{k: o[k] for k in ("clip_seconds", "max_clips", "aspect", "preset", "language",
{i}                           "whisper_model", "blur_bg")}}
{i}brief = str(o.get("brief") or "").strip()[:4000]       # opsional; kosong = tidak disimpan
{i}if brief:
{i}    out["brief"] = brief
{i}return out
'''

BRIEF_FIELD = '    brief: str | None = Field(None, max_length=4000)\n'

BRIEF_TEXTAREA = '''{i}<Field label="Campaign brief (opsional)" hint="Tulis kata kunci atau frasa penting. Tanda kutip untuk frasa persis. Awali larangan dengan 'jangan' atau 'hindari'. Bagian yang butuh makna atau visual (sentimen, proporsi gameplay, gaya editing) tidak bisa dinilai dari transkrip dan akan ditandai.">
{i}  <textarea className={{inputCls + " py-3"}} rows={{5}} maxLength={{4000}} value={{opts.brief}} onChange={{e => setOpts({{...opts, brief: e.target.value}})}} placeholder={{'Contoh:\\nFokus: "nama produk", reaksi seru\\nHook kuat di awal: pertanyaan\\nJangan ada spoiler'}} />
{i}</Field>
'''

BRIEF_PANEL = '''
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
'''


def _after(text_fn):
    return lambda m: m.group(0) + text_fn(m.group(1))


# (file, deskripsi, wajib, regex, fungsi-ganti, penanda-sudah-terpasang)
EDITS = [
    ("backend/app/detect.py", "parameter opsional score_adjust", True,
     r"(min_ratio: float = 0\.6, max_ratio: float = 1\.25)\) -> list\[Candidate\]:",
     lambda m: m.group(1) + ", score_adjust=None) -> list[Candidate]:", "score_adjust=None"),
    ("backend/app/detect.py", "terapkan penyesuaian skor brief pada tiap kandidat", True,
     r"^([ \t]*)score -= abs\(dur - target\) / target \* 8[^\n]*\n",
     _after(lambda i: (f"{i}if score_adjust is not None:                  # opsional: campaign brief\n"
                       f"{i}    delta, extra = score_adjust(window)\n"
                       f"{i}    score, reasons = score + delta, extra + reasons    # urutan memakai skor mentah\n")),
     "score_adjust(window)"),
    ("backend/app/detect.py", "skor yang ditampilkan dibatasi maksimal 100", True,
     r"^([ \t]*)return sorted\(picked, key=lambda c: c\.score, reverse=True\)\n",
     lambda m: (f"{m.group(1)}for c in picked:                                  # sorted() stabil: urutan tidak berubah\n"
                f"{m.group(1)}    c.score = min(c.score, 100.0)\n" + m.group(0)), "c.score = min(c.score, 100.0)"),
    ("backend/app/pipeline.py", "analisis memakai brief jika ada", True,
     r'^([ \t]*)cands = detect\.detect_clips\(tr\["segments"\], target=target,\s*'
     r'max_clips=min\(int\(opts\.get\("max_clips", 5\)\), cfg\.max_clips\)\)\n',
     lambda m: PIPELINE_BLOCK.format(i=m.group(1)), "brief_mod.parse_brief"),
    ("backend/app/main.py", "field brief pada UrlIn", True,
     r"class UrlIn\(BaseModel\):(?:(?!\nclass ).)*?whisper_model: str \| None = None\n",
     lambda m: m.group(0) + BRIEF_FIELD, "UrlIn_brief"),
    ("backend/app/main.py", "field brief pada UploadInit", True,
     r"class UploadInit\(BaseModel\):(?:(?!\nclass ).)*?whisper_model: str \| None = None\n",
     lambda m: m.group(0) + BRIEF_FIELD, "UploadInit_brief"),
    ("backend/app/main.py", "clean_options menyimpan brief (opsional)", True,
     r'^([ \t]*)return \{k: o\[k\] for k in \("clip_seconds", "max_clips", "aspect", "preset", "language",\s*'
     r'"whisper_model", "blur_bg"\)\}\n',
     lambda m: CLEAN_BLOCK.format(i=m.group(1)), 'out["brief"] = brief'),
    ("backend/app/main.py", "field brief pada RedetectIn", True,
     r"(class RedetectIn\(BaseModel\):(?:(?!\nclass ).)*?max_clips: int = Field\(ge=1, le=20\)\n)",
     lambda m: m.group(0) + BRIEF_FIELD, "RedetectIn_brief"),
    ("backend/app/main.py", "redetect menerima brief baru", True,
     r'^[ \t]*"max_clips": min\(body\.max_clips, cfg\.max_clips\)\}\n',
     lambda m: m.group(0) + REDETECT_BLOCK, "body.brief is not None"),
    ("frontend/src/pages/Finder.tsx", "tipe Options + default brief", True,
     r"whisper_model: string \};", lambda m: "whisper_model: string; brief: string };", "brief: string"),
    ("frontend/src/pages/Finder.tsx", "nilai awal brief", True,
     r'whisper_model: "base" \};', lambda m: 'whisper_model: "base", brief: "" };', 'brief: "" }'),
    ("frontend/src/pages/Finder.tsx", "textarea Campaign brief di form", True,
     r"^([ \t]*)\{busy && source === \"upload\" &&",
     lambda m: BRIEF_TEXTAREA.format(i=m.group(1)) + m.group(0), "Campaign brief (opsional)"),
    ("frontend/src/pages/Finder.tsx", "panel brief di halaman hasil", True,
     r"^([ \t]*)\{project\.status === \"ready\" && <>\n",
     lambda m: f'{m.group(1)}{{project.status === "ready" && <BriefPanel project={{project}} onDone={{load}} />}}\n' + m.group(0),
     "<BriefPanel project"),
    ("frontend/src/pages/Finder.tsx", "komponen BriefPanel", True,
     r"\Z", lambda m: BRIEF_PANEL, "function BriefPanel"),
]

# Penanda khusus untuk edit yang teksnya tidak unik (UrlIn/UploadInit/RedetectIn): periksa lewat kelas masing-masing.
CLASS_MARKERS = {
    "UrlIn_brief": r"class UrlIn\(BaseModel\):(?:(?!\nclass ).)*?brief: str \| None",
    "UploadInit_brief": r"class UploadInit\(BaseModel\):(?:(?!\nclass ).)*?brief: str \| None",
    "RedetectIn_brief": r"class RedetectIn\(BaseModel\):(?:(?!\nclass ).)*?brief: str \| None",
}


def already(text, marker):
    if marker in CLASS_MARKERS:
        return re.search(CLASS_MARKERS[marker], text, flags=re.S) is not None
    return marker in text


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    check_only = "--check" in sys.argv
    texts, plan, problems = {}, [], 0
    for rel, desc, required, pattern, repl, marker in EDITS:
        path = os.path.join(root, rel)
        if not os.path.exists(path):
            print(f"  [TIDAK ADA] {rel} - {desc}")
            problems += required
            continue
        if rel not in texts:
            with open(path, encoding="utf-8", newline="") as f:
                texts[rel] = f.read()
        text = texts[rel]
        if already(text, marker):
            print(f"  [sudah ada] {rel} - {desc}")
            continue
        found = list(re.finditer(pattern, text, flags=re.M | re.S))
        if len(found) != 1:
            kind = "TIDAK COCOK" if not found else f"AMBIGU ({len(found)} lokasi)"
            print(f"  [{kind}] {rel} - {desc}")
            problems += required
            continue
        m = found[0]
        texts[rel] = text[:m.start()] + repl(m) + text[m.end():]
        plan.append(rel)
        print(f"  [siap ubah] {rel} - {desc}")
    if problems:
        print(f"\nDIBATALKAN: {problems} titik ubah wajib tidak cocok. Tidak ada file yang diubah.")
        sys.exit(2)
    if check_only:
        print("\nPemeriksaan OK: semua titik ubah cocok (belum ada yang ditulis).")
        return
    for rel in sorted(set(plan)):
        path = os.path.join(root, rel)
        with open(path + ".tmp", "w", encoding="utf-8", newline="") as f:
            f.write(texts[rel])
        os.replace(path + ".tmp", path)
    print(f"\nSELESAI: {len(plan)} perubahan diterapkan pada {len(set(plan))} file." if plan else "\nTidak ada yang perlu diubah.")


if __name__ == "__main__":
    main()
