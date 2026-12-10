import json, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import media, subtitles, detect, framing, security


def make_source(path: Path, w=1280, h=720, secs=12):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"testsrc2=size={w}x{h}:rate=25:duration={secs}", "-f", "lavfi", "-i",
                    f"sine=frequency=440:duration={secs}", "-c:v", "libx264", "-pix_fmt",
                    "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)


def streams(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams",
                        "-show_format", str(path)], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


WORDS = [{"w": w, "start": 0.4 * i, "end": 0.4 * i + 0.35}
         for i, w in enumerate("Ini adalah tes subtitle untuk Clipper Studio dengan kata kata".split())]


class MediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.src = cls.dir / "src.mp4"
        make_source(cls.src)
        cls.info = media.probe(cls.src)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def render(self, name, aspect, preset="classic_white", **kw):
        ass = self.dir / f"{name}.ass"
        ass.write_text(subtitles.build_ass(WORDS, aspect, preset))
        out = self.dir / f"{name}.mp4"
        prog = []
        media.render_clip(self.src, out, 1.0, 7.0, aspect=aspect, src_w=self.info["width"],
                          src_h=self.info["height"], ass_path=ass, on_progress=prog.append, **kw)
        s = streams(out)
        v = next(x for x in s["streams"] if x["codec_type"] == "video")
        a = next(x for x in s["streams"] if x["codec_type"] == "audio")
        self.assertEqual(v["codec_name"], "h264")
        self.assertEqual(a["codec_name"], "aac")
        self.assertAlmostEqual(float(s["format"]["duration"]), 6.0, delta=0.4)
        self.assertGreater(len(prog), 0)
        self.assertEqual(prog[-1], 1.0)
        return v

    def test_probe(self):
        self.assertEqual((self.info["width"], self.info["height"]), (1280, 720))
        self.assertTrue(self.info["has_audio"])

    def test_vertical(self):
        v = self.render("v", "9:16")
        self.assertEqual((v["width"], v["height"]), (1080, 1920))

    def test_square(self):
        v = self.render("s", "1:1", "bold_yellow")
        self.assertEqual((v["width"], v["height"]), (1080, 1080))

    def test_landscape_native(self):
        v = self.render("l", "16:9", "podcast")
        self.assertEqual((v["width"], v["height"]), (1920, 1080))

    def test_blur_background(self):
        v = self.render("b", "9:16", "tiktok", blur_bg=True)
        self.assertEqual((v["width"], v["height"]), (1080, 1920))

    def test_keyframed_crop_and_karaoke(self):
        v = self.render("k", "9:16", "karaoke", keyframes=[(0.0, 0.3), (3.0, 0.5), (6.0, 0.7)])
        self.assertEqual((v["width"], v["height"]), (1080, 1920))

    def test_no_audio_source(self):
        silent = self.dir / "silent.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(self.src), "-an", "-c:v", "copy",
                        str(silent)], check=True)
        out = self.dir / "silent_out.mp4"
        media.render_clip(silent, out, 0, 4, aspect="9:16", src_w=1280, src_h=720, has_audio=False)
        self.assertFalse(any(x["codec_type"] == "audio" for x in streams(out)["streams"]))

    def test_bad_file_rejected(self):
        bad = self.dir / "bad.mp4"
        bad.write_bytes(b"not a video at all")
        with self.assertRaises(media.MediaError):
            media.probe(bad)

    def test_all_presets_build_ass(self):
        for name in subtitles.PRESETS:
            ass = subtitles.build_ass(WORDS, "9:16", name)
            self.assertIn("Dialogue:", ass)
            self.assertIn("PlayResY: 1920", ass)


class SubtitleTests(unittest.TestCase):
    def test_retext_same_count(self):
        out = subtitles.retext_words(WORDS[:3], "a b c")
        self.assertEqual([w["w"] for w in out], ["a", "b", "c"])
        self.assertEqual(out[0]["start"], WORDS[0]["start"])

    def test_retext_different_count_keeps_span(self):
        out = subtitles.retext_words(WORDS[:3], "satu dua tiga empat")
        self.assertEqual(len(out), 4)
        self.assertAlmostEqual(out[0]["start"], WORDS[0]["start"])
        self.assertAlmostEqual(out[-1]["end"], WORDS[2]["end"])

    def test_override_sanitised(self):
        st = subtitles.resolve_style("classic_white", {"size_pct": 999, "position": "evil", "x": 1})
        self.assertLessEqual(st.size_pct, 30)
        self.assertEqual(st.position, "bottom")

    def test_text_injection_stripped(self):
        ass = subtitles.build_ass([{"w": "{\\pos(0,0)}hi", "start": 0, "end": 1}], "9:16")
        self.assertNotIn("{\\pos", ass)


class DetectTests(unittest.TestCase):
    def test_picks_hook_and_no_overlap(self):
        segs = []
        t = 0.0
        for i in range(40):
            text = "Kenapa ini rahasia terbesar yang jarang dibahas?" if i == 20 else f"Kalimat biasa nomor {i}."
            segs.append({"start": t, "end": t + 4.0, "text": text})
            t += 4.5
        res = detect.detect_clips(segs, target=30, max_clips=3)
        self.assertTrue(1 <= len(res) <= 3)
        top = res[0]
        self.assertLessEqual(top.start, 20 * 4.5 + 0.1)
        self.assertGreaterEqual(top.end, 20 * 4.5)
        for a in res:
            for b in res:
                if a is not b:
                    self.assertTrue(a.end <= b.start or a.start >= b.end)

    def test_short_video_fallback(self):
        res = detect.detect_clips([{"start": 0, "end": 8, "text": "Halo semuanya."}], target=30)
        self.assertEqual(len(res), 1)

    def test_empty(self):
        self.assertEqual(detect.detect_clips([], 30), [])


class FramingTests(unittest.TestCase):
    def test_smooth_track_deadzone(self):
        s = [(i, 0.5 + (0.01 if i % 2 else 0)) for i in range(10)]
        self.assertEqual(len(framing.smooth_track(s)), 1)
        moving = [(i, 0.2 + 0.08 * i) for i in range(8)]
        self.assertGreater(len(framing.smooth_track(moving)), 1)

    def test_no_face_falls_back(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "s.mp4"
            make_source(src, secs=4)
            keys, note = framing.face_track(src, 0, 4)
            self.assertEqual(keys, [])
            self.assertTrue(note)


class ScrubTests(unittest.TestCase):
    def test_scrub_hides_server_paths_but_keeps_text(self):
        from app.pipeline import scrub
        out = scrub("FFmpeg gagal: /home/codespace/clipper-data/uploads/a.mp4: Invalid data. H.264/AAC 9:16/1:1")
        self.assertNotIn("/home", out)
        self.assertIn("H.264/AAC", out)
        self.assertIn("9:16/1:1", out)
        self.assertLessEqual(len(scrub("x" * 5000)), 400)


class SecurityTests(unittest.TestCase):
    def test_password(self):
        h = security.hash_password("rahasia123")
        self.assertTrue(security.verify_password("rahasia123", h))
        self.assertFalse(security.verify_password("salah", h))
        self.assertFalse(security.verify_password("x", "garbage"))

    def test_token_scope_and_expiry(self):
        tok = security.make_token("k" * 32, "7", "api", 60)
        self.assertEqual(security.read_token("k" * 32, tok, "api"), "7")
        self.assertIsNone(security.read_token("k" * 32, tok, "media:1"))
        self.assertIsNone(security.read_token("z" * 32, tok, "api"))
        self.assertIsNone(security.read_token("k" * 32, security.make_token("k" * 32, "7", "api", -5), "api"))
        self.assertIsNone(security.read_token("k" * 32, tok[:-2] + "xx", "api"))

    def test_url_validation(self):
        bad = ["ftp://x.com/a", "http://user:pw@example.com", "http://127.0.0.1/a",
               "http://localhost/a", "http://169.254.169.254/latest", "http://10.0.0.5/a",
               "https://example.com:8080/a", "javascript:alert(1)", ""]
        for u in bad:
            with self.assertRaises(security.UrlError, msg=u):
                security.validate_url(u)
        self.assertEqual(security.validate_url("https://youtu.be/abc", resolve=False), "https://youtu.be/abc")

    def test_filename_and_sniff(self):
        self.assertEqual(security.safe_filename("../../etc/pass wd.MP4"), "pass_wd.mp4")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.mp4"
            p.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\0" * 20)
            self.assertEqual(security.sniff_container(p), "mp4")
            p.write_bytes(b"MZ\x90\x00" + b"\0" * 20)
            self.assertIsNone(security.sniff_container(p))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class DownloaderTests(unittest.TestCase):
    def test_command_has_retries_and_safe_output_template(self):
        from app.downloader import build_command
        cmd = build_command("https://example.com/video", Path("/tmp/out"), 500, 60)
        self.assertIn("--retries", cmd)
        self.assertIn("--socket-timeout", cmd)
        self.assertIn("--max-filesize", cmd)
        self.assertEqual(cmd[-1], "https://example.com/video")
        self.assertIn("--no-exec", cmd)

    def test_friendly_bot_detection_is_clear(self):
        from app.downloader import _friendly
        msg = _friendly("ERROR: Sign in to confirm you're not a bot")
        self.assertIn("server cloud", msg)
        self.assertIn("upload", msg.lower())

    def test_friendly_unsupported_url(self):
        from app.downloader import _friendly
        self.assertIn("belum didukung", _friendly("ERROR: Unsupported URL"))
