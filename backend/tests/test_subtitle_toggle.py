"""Tes toggle subtitle saat export: export sungguhan (FFmpeg), bandingkan piksel area subtitle."""
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from app import media, pipeline, transcribe
from app.config import load_settings
from app.db import DB


def make_source(path: Path, secs=6):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"testsrc2=size=640x360:rate=25:duration={secs}", "-f", "lavfi", "-i",
                    f"sine=frequency=440:duration={secs}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(path)], check=True)


def bottom_region(video: Path, t: float = 1.2) -> np.ndarray:
    """Frame pada detik t, abu-abu 270x270, bagian bawah 40% (tempat subtitle)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                          "-vf", "scale=270:270,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(270, 270)[162:].astype(np.float32)


WORDS = [{"w": w, "start": 0.3 + 0.35 * i, "end": 0.3 + 0.35 * i + 0.3}
         for i, w in enumerate("HALO INI TES SUBTITLE BESAR DI TENGAH BAWAH VIDEO".split())]


class SubtitleToggleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["DATA_DIR"] = self.tmp.name
        self.cfg = load_settings()
        self.db = DB(self.cfg.db_path)
        uid = self.db.create_user("owner", "x")
        self.pid = self.db.create_project(uid, title="t", source_type="upload", options={})
        src = self.cfg.uploads_dir / f"{self.pid}.mp4"
        make_source(src)
        info = media.probe(src)
        self.db.update_project(self.pid, video_path=str(src), duration=info["duration"], width=info["width"],
                               height=info["height"], has_audio=1, status="ready")

    def tearDown(self):
        self.tmp.cleanup()

    def new_clip(self, words):
        return self.db.add_clip(self.pid, start=0.0, end=5.0, title="k", words=words,
                                aspect="1:1", preset="bold_yellow")

    def export(self, cid) -> Path:
        pipeline.run_export({"clip_id": cid, "project_id": self.pid}, self.db, self.cfg, lambda *a: None)
        clip = self.db.clip(cid)
        self.assertEqual(clip["export_status"], "done", clip)
        return Path(clip["export_path"])

    def test_default_is_on_and_subtitles_are_burned_in(self):
        cid = self.new_clip(WORDS)
        self.assertIs(self.db.clip(cid)["subtitles"], True)
        base = bottom_region(self.export(self.new_clip([])))      # klip yang sama tanpa kata sama sekali
        on = bottom_region(self.export(cid))
        self.assertGreater(float(np.abs(on - base).mean()), 2.0, "subtitle seharusnya terlihat")

    def test_off_hides_subtitles_without_touching_transcript(self):
        cid = self.new_clip(WORDS)
        words_before = self.db.clip(cid)["words"]
        # transkripsi ulang dilarang: jika dipanggil, tes gagal
        real = transcribe.transcribe_audio
        transcribe.transcribe_audio = lambda *a, **k: self.fail("transkripsi ulang dipanggil")
        try:
            base = bottom_region(self.export(self.new_clip([])))
            self.db.update_clip(cid, subtitles=False)
            off = bottom_region(self.export(cid))
        finally:
            transcribe.transcribe_audio = real
        self.assertLess(float(np.abs(off - base).mean()), 0.5, "subtitle tidak boleh tampil saat dimatikan")
        clip = self.db.clip(cid)
        self.assertIs(clip["subtitles"], False)
        self.assertEqual(clip["words"], words_before, "teks subtitle harus tetap utuh")

    def test_toggle_back_on_and_editing_still_work(self):
        cid = self.new_clip(WORDS)
        base = bottom_region(self.export(self.new_clip([])))
        self.db.update_clip(cid, subtitles=False)
        self.export(cid)
        edited = [dict(w, w="EDIT") if i == 0 else w for i, w in enumerate(WORDS)]
        self.db.update_clip(cid, words=edited, subtitles=True)       # edit teks saat toggle mati/hidup
        on_again = bottom_region(self.export(cid))
        self.assertGreater(float(np.abs(on_again - base).mean()), 2.0)
        self.assertEqual(self.db.clip(cid)["words"][0]["w"], "EDIT")

    def test_old_database_without_column_is_migrated(self):
        path = Path(self.tmp.name) / "old.db"
        c = sqlite3.connect(path)
        c.executescript("""
            CREATE TABLE projects(id TEXT PRIMARY KEY, user_id INTEGER, title TEXT);
            CREATE TABLE clips(id TEXT PRIMARY KEY, project_id TEXT, start REAL, "end" REAL, score REAL,
              title TEXT, reasons TEXT, words TEXT, aspect TEXT DEFAULT '9:16', preset TEXT DEFAULT 'classic_white',
              style TEXT DEFAULT '{}', crop_x REAL, blur_bg INTEGER DEFAULT 0, normalize INTEGER DEFAULT 1,
              export_status TEXT DEFAULT 'none', export_path TEXT, export_error TEXT, export_note TEXT, created_at REAL);
            INSERT INTO projects VALUES('p1',1,'lama');
            INSERT INTO clips(id,project_id,start,"end",title,words) VALUES('c1','p1',1,9,'klip lama','[]');
        """)
        c.commit()
        c.close()
        db = DB(path)
        self.assertIs(db.clip("c1")["subtitles"], True)              # klip lama: subtitle tetap tampil
        DB(path)                                                      # membuka lagi tidak error


if __name__ == "__main__":
    unittest.main(verbosity=2)
