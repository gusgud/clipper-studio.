"""Small extractive summaries from Whisper transcript words; no external API required."""
from __future__ import annotations

import re
from collections import Counter

_STOP = set("yang dan di ke dari untuk dengan ini itu adalah atau pada dalam tidak akan bisa ada saya kamu kita mereka dia nya sudah juga lebih sangat agar karena kalau saat sebagai tentang oleh the and for with this that from have has are was were you your our their they them then than into onto not but can could would should what when where why how a an of to in on is it be as at by or if we i he she his her its".split())


def summarize_words(words: list[dict], limit: int = 320) -> str:
    """Return up to two representative transcript sentences, in original order."""
    text = re.sub(r"\s+", " ", " ".join(str(w.get("w", "")).strip() for w in words)).strip()
    if not text:
        return "Belum ada transkrip yang cukup untuk diringkas."
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text) if s.strip()]
    if len(sentences) <= 2:
        result = " ".join(sentences)
        return result if len(result) <= limit else result[:limit - 1].rstrip() + "…"
    tokens = [re.findall(r"[\w']+", s.lower()) for s in sentences]
    freq = Counter(t for row in tokens for t in row if len(t) > 2 and t not in _STOP)
    scored = []
    for i, row in enumerate(tokens):
        if not row:
            continue
        score = sum(freq[t] for t in row if t in freq) / max(len(row) ** 0.5, 1)
        # Mildly favor opening and closing statements while avoiding a position-only summary.
        score += 0.15 if i == 0 else 0.0
        scored.append((score, i))
    chosen = sorted(i for _, i in sorted(scored, reverse=True)[:2])
    result = " ".join(sentences[i] for i in chosen)
    if len(result) > limit:
        result = result[:limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return result
