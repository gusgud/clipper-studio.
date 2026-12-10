import unittest
from app.summarize import summarize_words


class SummaryTests(unittest.TestCase):
    def test_empty_words_has_fallback(self):
        self.assertTrue(summarize_words([]))

    def test_summary_uses_transcript_content(self):
        text = "Kita harus memahami cara kerja sistem ini. Sistem ini membantu menghemat waktu setiap hari. Kemudian kita akan membahas contoh penerapannya."
        words = [{"w": token} for token in text.split()]
        result = summarize_words(words)
        self.assertTrue(result)
        self.assertLessEqual(len(result), 320)
        self.assertIn("sistem", result.lower())

    def test_long_summary_is_truncated(self):
        words = [{"w": ("kata " * 100) + "."}]
        self.assertLessEqual(len(summarize_words(words)), 320)


if __name__ == "__main__":
    unittest.main()
