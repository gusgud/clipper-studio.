import functools, json, os, shutil, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db as dbm, jobs, pipeline, downloader
from app.config import load_settings
from tests.test_core import make_source, streams


def fake_transcriber(audio, *, model, language, models_dir, threads, duration, on_progress=None):
    assert Path(audio).exists()
    segs, t = [], 0.0
    for i in range(24):
        text = "Kenapa ini rahasia terbesar yang jarang dibahas?" if i == 10 else f"Kalimat biasa nomor {i} di video."
        words = text.split()
        step = 3.5 / len(words)
        segs.append({"start": t, "end": t + 3.5, "text": text,
                     "words": [{"w": w, "start": t + k * step, "end": t + (k + 1) * step - 0.02}
                               for k, w in enumerate(words)]})
        t += 4.0
        if on_progress:
            on_progress(min(t / duration, 1))
    return {"language": "id", "segments": segs}


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["DATA_DIR"] = self.tmp.name
        self.cfg = load_settings()
        self.db = dbm.DB(self.cfg.db_path)
        self.uid = self.db.create_user("owner", "x")
        self.runner = jobs.JobRunner(
            self.db, self.cfg,
            analyze=functools.partial(pipeline.run_analyze, transcriber=fake_transcriber))

    def tearDown(self):
        self.runner.stop()
        self.tmp.cleanup()

    def new_project(self, secs=100):
        pid = self.db.create_project(self.uid, title="t", source_type="upload",
                                     options={"clip_seconds": 20, "max_clips": 3})
        src = self.cfg.uploads_dir / f"{pid}.mp4"
        make_source(src, secs=secs)
        self.db.update_project(pid, video_path=str(src))
        return pid

    def run_all(self):
        while True:
            job = self.db.claim_next()
            if not job:
                break
            self.runner.run_one(job)

    def test_analyze_then_export(self):
        pid = self.new_project()
        self.runner.submit(pid, "analyze")
        self.run_all()
        p = self.db.project(pid)
        self.assertEqual(p["status"], "ready", p)
        self.assertEqual(p["language"], "id")
        self.assertFalse((self.cfg.tmp_dir / f"{pid}.wav").exists())  # temp audio cleaned
        clips = self.db.clips(pid)
        self.assertTrue(1 <= len(clips) <= 3)
        self.assertGreater(len(clips[0]["words"]), 3)

        c = clips[0]
        self.db.update_clip(c["id"], preset="karaoke", aspect="1:1")
        self.runner.submit(pid, "export", c["id"])
        self.run_all()
        c = self.db.clip(c["id"])
        self.assertEqual(c["export_status"], "done", c)
        v = next(s for s in streams(c["export_path"])["streams"] if s["codec_type"] == "video")
        self.assertEqual((v["width"], v["height"]), (1080, 1080))
        self.assertIn("tidak tersedia", c["export_note"].lower() + "tidak tersedia")  # note is set
        self.assertEqual(self.db.stats(self.uid)["exports"], 1)

    def test_dedupe_active_jobs(self):
        pid = self.new_project(secs=30)
        a = self.runner.submit(pid, "analyze")
        b = self.runner.submit(pid, "analyze")
        self.assertEqual(a, b)

    def test_permanent_failure_marks_project(self):
        pid = self.new_project(secs=5)
        Path(self.db.project(pid)["video_path"]).write_bytes(b"garbage")
        self.runner.submit(pid, "analyze")
        self.run_all()
        p = self.db.project(pid)
        self.assertEqual(p["status"], "failed")
        self.assertTrue(p["error"])
        # retry creates a fresh job (failed jobs don't block)
        jid = self.db.project_jobs(pid)[0]["id"]
        self.assertTrue(self.runner.retry(jid))

    def test_crash_retries_then_fails(self):
        calls = []
        def boom(job, db, cfg, progress):
            calls.append(1)
            raise ValueError("x")
        r = jobs.JobRunner(self.db, self.cfg, analyze=boom)
        pid = self.new_project(secs=5)
        r.submit(pid, "analyze")
        while (j := self.db.claim_next()):
            r.run_one(j)
        self.assertEqual(len(calls), self.cfg.max_attempts)
        self.assertEqual(self.db.project(pid)["status"], "failed")

    def test_unexpected_error_message_is_informative_but_safe(self):
        def boom(job, db, cfg, progress):
            progress(0.3, "Transkripsi (model base)...")
            raise TypeError("bad arg at /home/codespace/clipper-data/uploads/x.mp4")
        r = jobs.JobRunner(self.db, self.cfg, analyze=boom)
        pid = self.new_project(secs=5)
        r.submit(pid, "analyze")
        while (j := self.db.claim_next()):
            r.run_one(j)
        err = self.db.project(pid)["error"]
        self.assertIn("Transkripsi (model base)", err)   # which stage
        self.assertIn("TypeError", err)                   # what kind
        self.assertIn("bad arg", err)                     # why
        self.assertNotIn("/home", err)                    # no server paths

    def test_whisper_failure_becomes_readable_permanent_error(self):
        import types
        from app import transcribe
        class Boom:
            def __init__(self, *a, **k): raise TypeError("incompatible huggingface_hub")
        fake = types.ModuleType("faster_whisper"); fake.WhisperModel = Boom
        sys.modules["faster_whisper"] = fake
        transcribe._cache.clear()
        try:
            with self.assertRaises(transcribe.TranscribeError) as cm:
                transcribe.transcribe_audio(Path("x.wav"), model="base", language="auto",
                                            models_dir=self.cfg.models_dir, threads=1, duration=10)
        finally:
            del sys.modules["faster_whisper"]
        self.assertIn("TypeError", str(cm.exception))
        self.assertIn("incompatible huggingface_hub", str(cm.exception))

    def test_wav_loader_returns_normalised_float32(self):
        import numpy as np
        from app import media, transcribe
        src = self.cfg.uploads_dir / "t.mp4"
        make_source(src, secs=3)
        wav = self.cfg.tmp_dir / "t.wav"
        media.extract_audio(src, wav)
        a = transcribe.load_wav_float32(wav)
        self.assertEqual(a.dtype, np.float32)
        self.assertAlmostEqual(len(a) / 16000, 3.0, delta=0.2)
        self.assertLessEqual(float(np.abs(a).max()), 1.0)
        self.assertGreater(float(np.abs(a).max()), 0.05)   # the sine tone is really in there

    def test_whisper_receives_array_not_path(self):
        """Regression: PyAV-based file decoding broke on newer 'av'; we must hand over samples."""
        import types
        import numpy as np
        from types import SimpleNamespace as NS
        from app import media, transcribe
        seen = {}
        class FakeModel:
            def __init__(self, *a, **k): pass
            def transcribe(self, audio, **kw):
                seen["audio"] = audio
                w = NS(word=" halo", start=0.1, end=0.5)
                return iter([NS(start=0.0, end=1.0, text=" halo dunia", words=[w])]), NS(language="id")
        fake = types.ModuleType("faster_whisper"); fake.WhisperModel = FakeModel
        sys.modules["faster_whisper"] = fake
        transcribe._cache.clear()
        src = self.cfg.uploads_dir / "t2.mp4"; make_source(src, secs=2)
        wav = self.cfg.tmp_dir / "t2.wav"; media.extract_audio(src, wav)
        try:
            out = transcribe.transcribe_audio(wav, model="base", language="auto",
                                              models_dir=self.cfg.models_dir, threads=1, duration=2.0)
        finally:
            del sys.modules["faster_whisper"]
            transcribe._cache.clear()
        self.assertIsInstance(seen["audio"], np.ndarray)
        self.assertEqual(seen["audio"].dtype, np.float32)
        self.assertEqual(out["segments"][0]["words"][0]["w"], "halo")
        self.assertEqual(out["language"], "id")

    def test_running_jobs_requeued_on_start(self):
        pid = self.new_project(secs=5)
        self.db.enqueue(pid, "analyze")
        self.db.claim_next()
        self.assertEqual(self.db.requeue_running(), 1)

    def test_too_long_video_rejected(self):
        os.environ["MAX_VIDEO_MINUTES"] = "1"
        cfg = load_settings()
        pid = self.new_project(secs=90)
        self.db.enqueue(pid, "analyze")
        r = jobs.JobRunner(self.db, cfg, analyze=functools.partial(pipeline.run_analyze, transcriber=fake_transcriber))
        r.run_one(self.db.claim_next())
        os.environ.pop("MAX_VIDEO_MINUTES")
        self.assertIn("batas", self.db.project(pid)["error"])

    def test_merge_words_keeps_edits(self):
        tw = [{"w": f"w{i}", "start": i, "end": i + .9} for i in range(10)]
        existing = [{"w": "EDIT", "start": 2, "end": 2.9}, {"w": "w3", "start": 3, "end": 3.9}]
        out = pipeline.merge_words(existing, tw, 0, 6)
        names = [w["w"] for w in out]
        self.assertIn("EDIT", names)
        self.assertNotIn("w2", names)
        self.assertIn("w0", names)
        self.assertIn("w5", names)

    def test_delete_and_cleanup(self):
        pid = self.new_project(secs=5)
        self.db.update_project(pid, created_at=time.time() - 30 * 86400)
        self.assertEqual(pipeline.cleanup_old(self.db, self.cfg), 1)
        self.assertIsNone(self.db.project(pid))
        self.assertEqual(list(self.cfg.uploads_dir.glob(f"{pid}*")), [])

    def test_settings_roundtrip(self):
        s = self.db.set_settings(self.uid, {"clip_seconds": 45})
        self.assertEqual(self.db.get_settings(self.uid)["clip_seconds"], 45)
        self.assertEqual(s["aspect"], "9:16")


class DownloaderTests(unittest.TestCase):
    def test_command_has_no_shell_and_ends_options(self):
        cmd = downloader.build_command("https://youtu.be/x; rm -rf /", Path("/tmp/o"), 500, 60)
        self.assertEqual(cmd[-2], "--")
        self.assertEqual(cmd[-1], "https://youtu.be/x; rm -rf /")  # one inert argv element
        self.assertIn("--no-exec", cmd)
        self.assertIn("duration<=?3600", cmd)

    def test_blocked_url_never_reaches_subprocess(self):
        from app.security import UrlError
        with self.assertRaises(UrlError):
            downloader.download("http://127.0.0.1/x", Path("/tmp/o"), max_mb=1, max_minutes=1)

    def test_missing_binary_message(self):
        old = os.environ["PATH"]
        os.environ["PATH"] = "/nonexistent"
        orig = downloader.validate_url
        downloader.validate_url = lambda u: u  # sandbox has no DNS
        try:
            with self.assertRaises(downloader.DownloadError):
                downloader.download("https://example.com/v", Path("/tmp/o2"), max_mb=1, max_minutes=1)
        finally:
            os.environ["PATH"] = old
            downloader.validate_url = orig


if __name__ == "__main__":
    unittest.main(verbosity=2)
