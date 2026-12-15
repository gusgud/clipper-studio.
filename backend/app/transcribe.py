"""Speech-to-text with faster-whisper (MIT) running locally on CPU.
Whisper model weights are MIT-licensed (OpenAI). Models download on first use."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

log = logging.getLogger("clipper.transcribe")

MODELS = ("tiny", "base", "small", "medium")
_cache: dict[str, object] = {}


class TranscribeError(RuntimeError):
    pass


def load_wav_float32(path: Path):
    """Read the 16 kHz mono PCM WAV that FFmpeg wrote and return float32 samples in [-1, 1].

    faster-whisper normally decodes files through PyAV, whose newest releases can break its
    av.open() call (e.g. 'unexpected keyword argument metadata_errors'). Handing it a numpy
    array makes it skip PyAV decoding entirely."""
    import wave
    import numpy as np
    with wave.open(str(path), "rb") as w:
        if w.getnchannels() != 1 or w.getframerate() != 16000 or w.getsampwidth() != 2:
            raise TranscribeError("Format audio sementara tidak sesuai (harus 16 kHz mono 16-bit).")
        raw = w.readframes(w.getnframes())
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    audio /= 32768.0
    return audio


import inspect as _inspect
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
        text = _re.sub(r"\s+", " ", s["text"]).strip()
        if not text:
            continue
        key = _re.sub(r"[^\w]+", "", text.lower())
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


def transcribe_audio(audio: Path, *, model: str, language: str, models_dir: Path,
                     threads: int, duration: float,
                     on_progress: Callable[[float], None] | None = None) -> dict:
    """Returns {'language': str, 'segments': [{'start','end','text','words':[{'w','start','end'}]}]}."""
    if model not in MODELS:
        raise TranscribeError("Model Whisper tidak dikenal.")
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise TranscribeError("faster-whisper belum terpasang di server.")
    try:
        if model not in _cache:
            _cache.clear()  # keep only one model in RAM on small servers
            log.info("loading Whisper model %s (first use downloads it)", model)
            _cache[model] = WhisperModel(model, device="cpu", compute_type="int8",
                                         cpu_threads=threads, download_root=str(models_dir))
        m = _cache[model]
        samples = load_wav_float32(audio)
        segs_iter, info = m.transcribe(samples, **_transcribe_options(m, language))  # type: ignore[attr-defined]
        out = []
        for s in segs_iter:
            words = [{"w": w.word.strip(), "start": float(w.start), "end": float(w.end)}
                     for w in (s.words or []) if w.word.strip()]
            out.append({"start": float(s.start), "end": float(s.end), "text": s.text.strip(),
                        "words": words})
            if on_progress and duration > 0:
                on_progress(min(s.end / duration, 1.0))
        return {"language": info.language, "segments": clean_segments(out)}
    except TranscribeError:
        raise
    except Exception as e:
        log.exception("Whisper failed (model=%s)", model)
        raise TranscribeError(f"Transkripsi gagal ({type(e).__name__}: {str(e)[:200]})")
