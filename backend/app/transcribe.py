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
        segs_iter, info = m.transcribe(  # type: ignore[attr-defined]
            samples, language=None if language == "auto" else language,
            word_timestamps=True, vad_filter=True, beam_size=1)
        out = []
        for s in segs_iter:
            words = [{"w": w.word.strip(), "start": float(w.start), "end": float(w.end)}
                     for w in (s.words or []) if w.word.strip()]
            out.append({"start": float(s.start), "end": float(s.end), "text": s.text.strip(),
                        "words": words})
            if on_progress and duration > 0:
                on_progress(min(s.end / duration, 1.0))
        return {"language": info.language, "segments": out}
    except TranscribeError:
        raise
    except Exception as e:
        log.exception("Whisper failed (model=%s)", model)
        raise TranscribeError(f"Transkripsi gagal ({type(e).__name__}: {str(e)[:200]})")
