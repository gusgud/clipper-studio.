"""Heuristic clip detection from a timed transcript. No paid API, no LLM required.

Scoring uses transcript signals only: hook strength of the opening sentence,
questions/emphasis, speech density, silence, and clean sentence boundaries.
It is a heuristic ranking, not a guarantee of virality."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

HOOK_WORDS = {
    "en": ["secret", "mistake", "never", "stop", "how to", "why", "what if", "nobody",
           "truth", "biggest", "worst", "best", "you need", "here's", "imagine", "wait",
           "crazy", "insane", "shocking", "the reason"],
    "id": ["rahasia", "kesalahan", "jangan", "kenapa", "ternyata", "cara ", "bayangkan",
           "gila", "kaget", "fakta", "terbesar", "terburuk", "terbaik", "harus tahu",
           "tunggu", "sebenarnya", "alasannya", "pernah nggak", "pernah gak"],
}
EMPHASIS = ["!", "?", "wow", "gila", "banget", "sumpah", "really", "actually", "literally"]


@dataclass
class Candidate:
    start: float
    end: float
    score: float
    title: str
    reasons: list[str] = field(default_factory=list)


def _hook_score(text: str) -> tuple[float, list[str]]:
    low = text.lower()
    pts, why = 0.0, []
    if "?" in text[:120]:
        pts += 12
        why.append("pembuka berupa pertanyaan")
    hits = [w for ws in HOOK_WORDS.values() for w in ws if w in low[:160]]
    if hits:
        pts += min(18, 8 * len(hits))
        why.append("kata pemicu perhatian: " + ", ".join(sorted(set(h.strip() for h in hits))[:3]))
    if re.search(r"\d", text[:100]):
        pts += 5
        why.append("angka di pembuka")
    n = len(text.split())
    if 4 <= n <= 18:
        pts += 5
    return pts, why


def _window_score(segs: list[dict]) -> tuple[float, list[str]]:
    text = " ".join(s["text"].strip() for s in segs)
    start, end = segs[0]["start"], segs[-1]["end"]
    dur = max(end - start, 1.0)
    words = len(text.split())
    reasons: list[str] = []

    hook, hook_why = _hook_score(segs[0]["text"])
    reasons += hook_why

    low = text.lower()
    emph = sum(low.count(e) for e in EMPHASIS)
    emph_pts = min(20.0, emph * 2.5)
    if emph_pts >= 7.5:
        reasons.append("banyak penekanan/pertanyaan")

    wps = words / dur
    density = 15.0 - min(15.0, abs(wps - 2.8) * 6)          # sweet spot ~2-3.5 words/sec
    spoken = sum(s["end"] - s["start"] for s in segs)
    silence_ratio = max(0.0, 1 - spoken / dur)
    density -= silence_ratio * 15
    if wps >= 2.0 and silence_ratio < 0.15:
        reasons.append("ritme bicara padat")

    questions = sum(1 for s in segs if "?" in s["text"])
    convo = min(10.0, questions * 3.0)

    boundary = 0.0
    if re.search(r"[.!?…]$", segs[-1]["text"].strip()):
        boundary += 6
        reasons.append("berakhir di akhir kalimat")

    score = 30 + hook + emph_pts + max(density, 0) + convo + boundary
    return max(0.0, min(score, 100.0)), reasons


def _title(text: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    first = re.split(r"(?<=[.!?])\s", t, maxsplit=1)[0]
    return (first[:57] + "...") if len(first) > 60 else first or "Klip"


def detect_clips(segments: list[dict], target: float, max_clips: int = 5,
                 min_ratio: float = 0.6, max_ratio: float = 1.25, score_adjust=None) -> list[Candidate]:
    """segments: [{'start','end','text'}] sorted by time."""
    segs = [s for s in segments if s["text"].strip() and s["end"] > s["start"]]
    if not segs:
        return []
    lo, hi = target * min_ratio, target * max_ratio
    total_end = segs[-1]["end"]
    cands: list[Candidate] = []

    for i in range(len(segs)):
        for j in range(i, len(segs)):
            dur = segs[j]["end"] - segs[i]["start"]
            if dur > hi:
                break
            if dur < lo:
                continue
            window = segs[i:j + 1]
            score, reasons = _window_score(window)
            score -= abs(dur - target) / target * 8        # prefer the requested length
            if score_adjust is not None:                  # opsional: campaign brief
                delta, extra = score_adjust(window)
                score, reasons = score + delta, extra + reasons    # urutan memakai skor mentah
            cands.append(Candidate(window[0]["start"], window[-1]["end"],
                                   round(max(score, 0), 1), _title(window[0]["text"]), reasons))

    # Short video / sparse transcript: fall back to one clip covering what exists.
    if not cands:
        window = [s for s in segs if s["start"] < segs[0]["start"] + hi]
        score, reasons = _window_score(window)
        return [Candidate(window[0]["start"], min(window[-1]["end"], total_end),
                          round(score, 1), _title(window[0]["text"]), reasons)]

    cands.sort(key=lambda c: c.score, reverse=True)
    picked: list[Candidate] = []
    for c in cands:
        if all(c.end <= p.start or c.start >= p.end for p in picked):
            picked.append(c)
        if len(picked) >= max_clips:
            break
    for c in picked:                                  # sorted() stabil: urutan tidak berubah
        c.score = min(c.score, 100.0)
    return sorted(picked, key=lambda c: c.score, reverse=True)
