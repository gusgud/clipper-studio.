"""Tes Campaign Brief: pengurai, penilai, detect (dengan/tanpa brief), dan pipeline analisis."""
import functools
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import brief as B
from app import detect, pipeline
from app.config import load_settings
from app.db import DB
from tests.test_core import make_source
from tests.test_pipeline import fake_transcriber

SAMPLE = """Fokus: "boss fight", combat, dan reaksi seru
Hook kuat di awal: pertanyaan atau "wait what"
Prioritas utama: momen kemenangan, clutch
Jangan ada spoiler dan hindari kata kasar
Jangan terlalu panjang
Proporsi gameplay 70% dan editing cepat dengan musik
Sentimen positif dan antusias"""


def fixture_segments():
    segs, t = [], 0.0
    for i in range(24):
        txt = "Kenapa ini rahasia terbesar yang jarang dibahas?" if i == 10 else f"Kalimat biasa nomor {i} di video."
        segs.append({"start": t, "end": t + 3.5, "text": txt, "words": []})
        t += 4.0
    return segs


def rows(cands):
    return [(c.start, c.end, c.score, c.title, c.reasons) for c in cands]


# Keluaran detect_clips dari kode SEBELUM fitur brief (diambil dari branch asli), target=20, max_clips=3.
GOLDEN = [
    (40.0, 59.5, 82.5, "Kenapa ini rahasia terbesar yang jarang dibahas?",
     ["pembuka berupa pertanyaan", "kata pemicu perhatian: kenapa, rahasia, terbesar", "berakhir di akhir kalimat"]),
    (0.0, 19.5, 51.7, "Kalimat biasa nomor 0 di video.", ["angka di pembuka", "berakhir di akhir kalimat"]),
    (20.0, 39.5, 51.7, "Kalimat biasa nomor 5 di video.", ["angka di pembuka", "berakhir di akhir kalimat"]),
]


class ParseTests(unittest.TestCase):
    def test_generic_brief_becomes_criteria(self):
        b = B.parse_brief(SAMPLE)
        self.assertEqual({"boss fight", "combat", "reaksi seru"}, set(b.focus))
        self.assertIn("wait what", b.hook)
        self.assertEqual({"kemenangan", "clutch"}, set(b.priority))
        self.assertEqual({"spoiler", "kata kasar"}, set(b.avoid))

    def test_what_cannot_be_judged_from_a_transcript_is_reported_not_faked(self):
        b = B.parse_brief(SAMPLE)
        joined = " | ".join(b.not_assessed).lower()
        for must in ("proporsi gameplay", "sentimen positif", "jangan terlalu panjang"):
            self.assertIn(must, joined)
        self.assertNotIn("terlalu", b.avoid + b.focus)        # kalimat umum tidak jadi penalti kata

    def test_works_for_any_topic_no_hardcoded_campaign_rules(self):
        b = B.parse_brief('Fokus: resep, "bumbu rahasia"\nHindari: iklan lain, kata kasar')
        self.assertIn("bumbu rahasia", b.focus)
        self.assertIn("resep", b.focus)
        self.assertEqual({"iklan lain", "kata kasar"}, set(b.avoid))

    def test_empty_brief_is_empty(self):
        for t in ("", "   \n  ", None):
            self.assertTrue(B.parse_brief(t).empty())

    def test_proper_names_are_kept_and_duplicates_collapsed(self):
        b = B.parse_brief("Sebutkan Brand Contoh dan kode promo")
        self.assertIn("Brand Contoh", b.focus)
        self.assertNotIn("Sebutkan Brand Contoh", b.focus)


class ScorerTests(unittest.TestCase):
    def setUp(self):
        mk = lambda t: {"start": 0, "end": 3, "text": t, "words": []}
        self.s0, self.s1, self.s2, self.s3 = mk("pembukaan wait what ini"), mk("boss fight dimulai"), mk("ada spoiler besar"), mk("biasa saja")
        brief = B.parse_brief('Fokus: boss fight\nHook: "wait what"\nJangan ada spoiler dan hindari kata kasar')
        self.adjust = B.make_scorer(brief, [self.s0, self.s1, self.s2, self.s3])

    def test_focus_boost(self):
        d, why = self.adjust([self.s1])
        self.assertEqual(d, 35.0)
        self.assertEqual(why, ["Sesuai brief (fokus): boss fight"])

    def test_hook_only_counts_at_the_opening_segment(self):
        self.assertEqual(self.adjust([self.s0, self.s1])[0], 50.0)   # fokus 35 + hook 15
        self.assertEqual(self.adjust([self.s1, self.s0])[0], 35.0)   # hook di segmen kedua tidak dihitung

    def test_prohibition_penalty_and_reason(self):
        d, why = self.adjust([self.s2])
        self.assertEqual(d, -70.0)
        self.assertTrue(why[0].startswith("Menyentuh larangan brief"))

    def test_no_match_means_no_effect(self):
        self.assertEqual(self.adjust([self.s3]), (0.0, []))


class DetectTests(unittest.TestCase):
    def test_without_brief_output_is_exactly_what_it_was_before(self):
        self.assertEqual(rows(detect.detect_clips(fixture_segments(), target=20, max_clips=3)), GOLDEN)
        self.assertEqual(rows(detect.detect_clips(fixture_segments(), target=20, max_clips=3, score_adjust=None)), GOLDEN)

    def test_neutral_adjust_changes_nothing(self):
        out = detect.detect_clips(fixture_segments(), target=20, max_clips=3, score_adjust=lambda w: (0.0, []))
        self.assertEqual(rows(out), GOLDEN)

    def test_focus_brief_changes_the_winner_and_explains_why(self):
        segs = fixture_segments()
        adj = B.make_scorer(B.parse_brief('Fokus: "nomor 17"'), segs)
        top = detect.detect_clips(segs, target=20, max_clips=3, score_adjust=adj)[0]
        self.assertTrue(top.start <= 68.0 and top.end >= 71.0, (top.start, top.end))   # memuat segmen ke-17
        self.assertTrue(top.reasons[0].startswith("Sesuai brief"))

    def test_displayed_scores_never_exceed_100(self):
        segs = fixture_segments()
        adj = B.make_scorer(B.parse_brief('Fokus: "nomor 17", "nomor 18", "nomor 19"\nPrioritas: "nomor 17"'), segs)
        out = detect.detect_clips(segs, target=20, max_clips=3, score_adjust=adj)
        self.assertTrue(all(0 <= c.score <= 100 for c in out))

    def test_prohibition_pushes_the_flagged_moment_down(self):
        segs = fixture_segments()
        adj = B.make_scorer(B.parse_brief('Jangan sebut "rahasia terbesar"'), segs)
        out = detect.detect_clips(segs, target=20, max_clips=3, score_adjust=adj)
        flagged = [c for c in out if c.start <= 40.0 <= c.end]
        self.assertTrue(all(c is not out[0] for c in flagged), "klip yang menyentuh larangan tidak boleh jadi nomor 1")


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["DATA_DIR"] = self.tmp.name
        self.cfg = load_settings()
        self.db = DB(self.cfg.db_path)
        self.uid = self.db.create_user("owner", "x")
        self.calls = 0

        def counting(*a, **k):
            self.calls += 1
            return fake_transcriber(*a, **k)
        self.analyze = functools.partial(pipeline.run_analyze, transcriber=counting)

    def tearDown(self):
        self.tmp.cleanup()

    def project(self, **extra):
        opts = {"clip_seconds": 20, "max_clips": 3, **extra}
        pid = self.db.create_project(self.uid, title="t", source_type="upload", options=opts)
        src = self.cfg.uploads_dir / f"{pid}.mp4"
        make_source(src, secs=10)
        self.db.update_project(pid, video_path=str(src))
        return pid

    def run_analysis(self, pid):
        self.analyze({"project_id": pid}, self.db, self.cfg, lambda *a: None)
        p = self.db.project(pid)
        self.assertEqual(p["status"], "ready", p)
        return p, sorted(((c["start"], c["end"], c["score"], tuple(c["reasons"])) for c in self.db.clips(pid)))

    def baseline(self):
        return sorted((c.start, c.end, c.score, tuple(c.reasons)) for c in
                      detect.detect_clips(fixture_segments(), target=20, max_clips=3))

    def test_no_brief_is_untouched(self):
        p, clips = self.run_analysis(self.project())
        self.assertNotIn("brief", p["options"])
        self.assertNotIn("brief_info", p["options"])
        self.assertEqual(clips, self.baseline())

    def test_brief_is_used_stored_and_explained(self):
        p, clips = self.run_analysis(self.project(brief='Fokus: "nomor 17"'))
        info = p["options"]["brief_info"]
        self.assertEqual(info["focus"], ["nomor 17"])
        self.assertGreaterEqual(info["matched_clips"], 1)
        self.assertNotEqual(clips, self.baseline())
        top = max(self.db.clips(p["id"]), key=lambda c: c["score"])
        self.assertIn("Sesuai brief (fokus): nomor 17", top["reasons"][0])
        self.assertTrue(top["start"] <= 68.0 and top["end"] >= 71.0)

    def test_change_then_clear_brief_without_retranscribing(self):
        pid = self.project()
        _, base = self.run_analysis(pid)
        opts = self.db.project(pid)["options"]
        self.db.update_project(pid, options={**opts, "brief": 'Fokus: "nomor 17"'})
        p, with_brief = self.run_analysis(pid)
        self.assertNotEqual(with_brief, base)
        self.assertIn("brief_info", p["options"])
        self.db.update_project(pid, options={k: v for k, v in p["options"].items() if k != "brief"})
        p, cleared = self.run_analysis(pid)
        self.assertEqual(cleared, base)                         # kembali persis seperti tanpa brief
        self.assertNotIn("brief_info", p["options"])
        self.assertEqual(self.calls, 1, "transkripsi tidak boleh diulang saat brief diubah")

    def test_brief_without_usable_terms_changes_nothing_but_says_so(self):
        p, clips = self.run_analysis(self.project(brief="Sentimen positif dan antusias"))
        self.assertEqual(clips, self.baseline())
        self.assertEqual(p["options"]["brief_info"]["matched_clips"], 0)
        self.assertTrue(p["options"]["brief_info"]["not_assessed"])

    def test_brief_that_matches_nothing_reports_zero(self):
        p, clips = self.run_analysis(self.project(brief='Fokus: "kata yang tidak pernah diucapkan"'))
        self.assertEqual(clips, self.baseline())
        self.assertEqual(p["options"]["brief_info"]["matched_clips"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
