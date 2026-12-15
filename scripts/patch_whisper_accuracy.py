#!/usr/bin/env python3
"""Tingkatkan akurasi Whisper Base (model TIDAK diganti) dengan perubahan minimal.

Periksa dulu semua titik ubah; jika ada yang tidak cocok, tidak ada file yang diubah.
Aman dijalankan ulang. Pemakaian: python3 scripts/patch_whisper_accuracy.py <folder-repo> [--check]
"""
import os
import re
import sys

MEDIA_CONST = '''import os as _os

# Filter ucapan sebelum Whisper: buang dengung <80 Hz dan desis >7,6 kHz, ratakan suara pelan.
# Murah di CPU. WHISPER_TUNING=off mematikannya (untuk membandingkan hasil).
AUDIO_FILTER = ("highpass=f=80,lowpass=f=7600,dynaudnorm=f=250:g=15:m=10"
                if _os.environ.get("WHISPER_TUNING", "on").lower() != "off" else "anull")


'''

TRANSCRIBE_HELPERS = '''import inspect as _inspect
import os as _os
import re as _re

# Petunjuk bahasa: membantu tanda baca dan huruf kapital pada model Base. Hanya dipakai jika bahasa dipilih.
_PROMPTS = {
    "id": "Berikut transkrip percakapan dalam bahasa Indonesia, lengkap dengan tanda baca dan huruf kapital.",
    "en": "The following is a transcript of a conversation in English, with proper punctuation and capitalization.",
}


def _transcribe_options(model, language):
    """Parameter transkripsi Whisper Base. WHISPER_TUNING=off = perilaku lama (untuk membandingkan)."""
    opts = {"word_timestamps": True, "vad_filter": True, "beam_size": 1,
            "language": None if language == "auto" else language}
    if _os.environ.get("WHISPER_TUNING", "on").lower() != "off":
        opts.update({
            "beam_size": 3,
            "condition_on_previous_text": False,   # cegah pengulangan/halusinasi yang menjalar
            "vad_parameters": {"min_silence_duration_ms": 700},   # potong segmen di jeda wajar (subtitle lebih rapi)
            "language_detection_segments": 4,      # deteksi bahasa dari beberapa potongan, bukan 30 detik pertama
        })
        if language in _PROMPTS:
            opts["initial_prompt"] = _PROMPTS[language]
    params = _inspect.signature(model.transcribe).parameters
    if any(p.kind is _inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return opts
    return {k: v for k, v in opts.items() if k in params}    # versi lama: lewati parameter yang tak dikenal


def clean_segments(segs):
    """Rapikan hasil: buang loop halusinasi, rapikan spasi, jaga timestamp tetap berurutan."""
    out, run, prev_key = [], 0, None
    for s in segs:
        text = _re.sub(r"\\s+", " ", s["text"]).strip()
        if not text:
            continue
        key = _re.sub(r"[^\\w]+", "", text.lower())
        if key and key == prev_key:
            run += 1
            if run >= 2:      # kemunculan ke-3 dst yang identik berturut-turut = loop halusinasi
                continue
        else:
            run, prev_key = 0, key
        start = max(float(s["start"]), 0.0)
        end = float(s["end"])
        if end <= start:
            end = start + 0.2
        if out and start < out[-1]["end"]:
            out[-1]["end"] = max(min(out[-1]["end"], start), out[-1]["start"] + 0.05)
        words, cursor = [], start
        for w in sorted(s.get("words", []), key=lambda x: x["start"]):
            ws = min(max(float(w["start"]), cursor), end)
            we = min(max(float(w["end"]), ws + 0.02), max(end, ws + 0.02))
            words.append({"w": w["w"], "start": ws, "end": we})
            cursor = we
        out.append({"start": start, "end": end, "text": text, "words": words})
    return out


'''

# (file, deskripsi, wajib, regex, fungsi-ganti, penanda-sudah-terpasang)
EDITS = [
    ("backend/app/media.py", "filter audio ucapan (konstanta)", True,
     r"^class MediaError\(RuntimeError\):", lambda m: MEDIA_CONST + m.group(0), "AUDIO_FILTER ="),
    ("backend/app/media.py", "extract_audio memakai filter", True,
     r'"-vn",\s*"-ac",\s*"1",', lambda m: '"-vn", "-af", AUDIO_FILTER, "-ac", "1",', '"-af", AUDIO_FILTER'),
    ("backend/app/transcribe.py", "parameter transkripsi + perapian hasil (fungsi bantu)", True,
     r"^def transcribe_audio\(", lambda m: TRANSCRIBE_HELPERS + m.group(0), "def _transcribe_options"),
    ("backend/app/transcribe.py", "panggilan transcribe memakai parameter baru", True,
     r'm\.transcribe\(\s*(?:#[^\n]*)?\s*samples,\s*language=None if language == "auto" else language,\s*'
     r"word_timestamps=True, vad_filter=True, beam_size=1\)",
     lambda m: "m.transcribe(samples, **_transcribe_options(m, language))  # type: ignore[attr-defined]",
     "_transcribe_options(m, language)"),
    ("backend/app/transcribe.py", "hasil dirapikan sebelum dikembalikan", True,
     r'return \{"language": info\.language, "segments": out\}',
     lambda m: 'return {"language": info.language, "segments": clean_segments(out)}', "clean_segments(out)"),
]


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    check_only = "--check" in sys.argv
    texts, plan, problems = {}, [], 0
    for rel, desc, required, pattern, repl, marker in EDITS:
        path = os.path.join(root, rel)
        if not os.path.exists(path):
            print(f"  [TIDAK ADA{'' if required else ', opsional'}] {rel} - {desc}")
            problems += required
            continue
        if rel not in texts:
            with open(path, encoding="utf-8", newline="") as f:
                texts[rel] = f.read()
        text = texts[rel]
        if marker in text:
            print(f"  [sudah ada] {rel} - {desc}")
            continue
        found = list(re.finditer(pattern, text, flags=re.M | re.S))
        if len(found) != 1:
            kind = "TIDAK COCOK" if not found else f"AMBIGU ({len(found)} lokasi)"
            print(f"  [{kind}{'' if required else ', opsional'}] {rel} - {desc}")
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
        print("\nPemeriksaan OK: semua titik ubah wajib cocok (belum ada yang ditulis).")
        return
    for rel in sorted(set(plan)):
        path = os.path.join(root, rel)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(texts[rel])
        os.replace(tmp, path)
    print(f"\nSELESAI: {len(plan)} perubahan diterapkan pada {len(set(plan))} file." if plan else "\nTidak ada yang perlu diubah.")


if __name__ == "__main__":
    main()
