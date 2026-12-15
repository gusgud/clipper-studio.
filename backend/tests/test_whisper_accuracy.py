"""Tes penyetelan akurasi Whisper Base: filter audio, parameter, perapian hasil, saklar pembanding."""
import os
import subprocess
import sys
import tempfile
import types
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from app import media, transcribe


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (1, 16000, 2)
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64)


def mag(x, hz):
    return float(np.abs(np.fft.rfft(x))[int(round(hz * len(x) / 16000))])


class FullModel:
    """Meniru WhisperModel versi baru (semua parameter dikenal)."""
    def transcribe(self, audio, language=None, word_timestamps=False, vad_filter=False, beam_size=5,
                   condition_on_previous_text=True, vad_parameters=None, initial_prompt=None,
                   temperature=0.0, language_detection_segments=1):
        raise NotImplementedError


class OldModel:
    """Meniru versi lama: tidak mengenal parameter baru."""
    def transcribe(self, audio, language=None, word_timestamps=False, vad_filter=False, beam_size=5):
        raise NotImplementedError


class AudioFilterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_rumble_is_reduced_relative_to_speech_band(self):
        src = self.d / "mix.wav"
        ffmpeg("-f", "lavfi", "-i", "sine=frequency=1000:duration=4", "-f", "lavfi", "-i",
               "sine=frequency=40:duration=4", "-filter_complex",
               "[0]volume=0.02[a];[1]volume=0.3[b];[a][b]amix=inputs=2:normalize=0", str(src))
        base, out = self.d / "base.wav", self.d / "out.wav"
        ffmpeg("-i", str(src), "-af", "anull", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(base))
        media.extract_audio(src, out)
        b, o = read_wav(base), read_wav(out)
        ratio_before, ratio_after = mag(b, 40) / mag(b, 1000), mag(o, 40) / mag(o, 1000)
        self.assertLess(ratio_after, ratio_before * 0.5, f"dengung 40 Hz harus berkurang ({ratio_before:.1f} -> {ratio_after:.1f})")

    def test_quiet_speech_is_brought_up(self):
        src = self.d / "quiet.wav"
        ffmpeg("-f", "lavfi", "-i", "sine=frequency=1000:duration=20,volume=0.01", str(src))
        base, out = self.d / "base.wav", self.d / "out.wav"
        ffmpeg("-i", str(src), "-af", "anull", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(base))
        media.extract_audio(src, out)
        rms = lambda x: float(np.sqrt(np.mean(x ** 2)))
        self.assertGreater(rms(read_wav(out)), rms(read_wav(base)) * 3)

    def test_output_format_unchanged_for_whisper(self):
        src = self.d / "t.wav"
        ffmpeg("-f", "lavfi", "-i", "sine=frequency=500:duration=2", str(src))
        out = self.d / "o.wav"
        media.extract_audio(src, out)
        read_wav(out)    # assert 16 kHz mono 16-bit di dalam

    def test_tuning_off_makes_filter_a_noop(self):
        r = subprocess.run([sys.executable, "-c", "from app import media; print(media.AUDIO_FILTER)"],
                           capture_output=True, text=True, cwd=str(Path(__file__).resolve().parents[1]),
                           env={**os.environ, "WHISPER_TUNING": "off"})
        self.assertEqual(r.stdout.strip(), "anull")


class OptionTests(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("WHISPER_TUNING",)}
        for k in self._env:
            os.environ.pop(k, None)

    def tearDown(self):
        for k, v in self._env.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def test_indonesian_gets_prompt_and_tuned_params(self):
        o = transcribe._transcribe_options(FullModel(), "id")
        self.assertEqual(o["language"], "id")
        self.assertEqual(o["beam_size"], 3)
        self.assertIs(o["condition_on_previous_text"], False)
        self.assertIn("Indonesia", o["initial_prompt"])
        self.assertTrue(o["word_timestamps"] and o["vad_filter"])
        self.assertEqual(o["vad_parameters"], {"min_silence_duration_ms": 700})
        self.assertNotIn("temperature", o)          # fallback suhu bawaan pustaka tidak diubah

    def test_auto_language_has_no_prompt_and_detects_from_several_segments(self):
        o = transcribe._transcribe_options(FullModel(), "auto")
        self.assertIsNone(o["language"])
        self.assertNotIn("initial_prompt", o)
        self.assertEqual(o["language_detection_segments"], 4)

    def test_old_library_version_skips_unknown_params(self):
        o = transcribe._transcribe_options(OldModel(), "id")
        self.assertEqual(set(o), {"language", "word_timestamps", "vad_filter", "beam_size"})

    def test_model_with_var_kwargs_gets_everything(self):
        class M:
            def transcribe(self, audio, **kw): pass
        self.assertIn("initial_prompt", transcribe._transcribe_options(M(), "en"))

    def test_off_switch_restores_previous_behaviour_exactly(self):
        os.environ["WHISPER_TUNING"] = "off"
        self.assertEqual(transcribe._transcribe_options(FullModel(), "id"),
                         {"word_timestamps": True, "vad_filter": True, "beam_size": 1, "language": "id"})


class CleanSegmentsTests(unittest.TestCase):
    def seg(self, s, e, text, words=()):
        return {"start": s, "end": e, "text": text,
                "words": [{"w": w, "start": a, "end": b} for w, a, b in words]}

    def test_hallucination_loop_is_cut_but_real_repeat_is_kept(self):
        segs = [self.seg(i, i + 0.9, "Terima kasih.") for i in range(5)] + [self.seg(6, 7, "Lanjut ya.")]
        out = transcribe.clean_segments(segs)
        self.assertEqual([s["text"] for s in out], ["Terima kasih.", "Terima kasih.", "Lanjut ya."])
        two = transcribe.clean_segments([self.seg(0, 1, "Ya."), self.seg(1, 2, "Ya.")])
        self.assertEqual(len(two), 2)

    def test_word_times_become_monotonic_and_inside_segment(self):
        s = self.seg(1.0, 3.0, "satu dua tiga", [("tiga", 2.5, 2.9), ("satu", 0.5, 1.4), ("dua", 1.3, 9.0)])
        w = transcribe.clean_segments([s])[0]["words"]
        self.assertEqual([x["w"] for x in w], ["satu", "dua", "tiga"])
        for a, b in zip(w, w[1:]):
            self.assertLessEqual(a["end"], b["start"] + 1e-9)
        self.assertTrue(all(1.0 <= x["start"] < x["end"] <= 3.0 + 0.02 for x in w))

    def test_overlapping_segments_and_bad_ends_are_fixed(self):
        out = transcribe.clean_segments([self.seg(0, 5, "a b"), self.seg(3, 3, "c d")])
        self.assertLessEqual(out[0]["end"], out[1]["start"])
        self.assertGreater(out[1]["end"], out[1]["start"])

    def test_blank_text_dropped_and_spaces_normalised(self):
        out = transcribe.clean_segments([self.seg(0, 1, "   "), self.seg(1, 2, "halo   dunia \n ya")])
        self.assertEqual([s["text"] for s in out], ["halo dunia ya"])


class EndToEndWithFakeModel(unittest.TestCase):
    def test_transcribe_audio_passes_tuned_options_and_cleans_output(self):
        seen = {}

        class FakeModel:
            def __init__(self, *a, **k): pass
            def transcribe(self, audio, language=None, word_timestamps=False, vad_filter=False, beam_size=5,
                           condition_on_previous_text=True, vad_parameters=None, initial_prompt=None,
                           temperature=0.0, language_detection_segments=1):
                seen.update(language=language, beam=beam_size, cond=condition_on_previous_text,
                            prompt=initial_prompt, is_array=isinstance(audio, np.ndarray))
                segs = [NS(start=0.0, end=0.9, text=" Halo ", words=[NS(word=" Halo", start=0.0, end=0.5)])]
                segs += [NS(start=1.0 + i, end=1.9 + i, text="Terima kasih.", words=[]) for i in range(4)]
                return iter(segs), NS(language="id")

        fake = types.ModuleType("faster_whisper")
        fake.WhisperModel = FakeModel
        sys.modules["faster_whisper"] = fake
        transcribe._cache.clear()
        with tempfile.TemporaryDirectory() as d:
            wav = Path(d) / "a.wav"
            ffmpeg("-f", "lavfi", "-i", "sine=frequency=500:duration=2", "-ac", "1", "-ar", "16000", str(wav))
            try:
                out = transcribe.transcribe_audio(wav, model="base", language="id", models_dir=Path(d), threads=1, duration=2.0)
            finally:
                del sys.modules["faster_whisper"]
                transcribe._cache.clear()
        if os.environ.get("WHISPER_TUNING", "on").lower() != "off":
            self.assertEqual((seen["language"], seen["beam"], seen["cond"]), ("id", 3, False))
            self.assertIn("Indonesia", seen["prompt"])
        self.assertTrue(seen["is_array"])
        self.assertEqual([s["text"] for s in out["segments"]], ["Halo", "Terima kasih.", "Terima kasih."])


if __name__ == "__main__":
    unittest.main(verbosity=2)
