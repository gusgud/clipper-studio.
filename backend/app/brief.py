"""Campaign brief: kriteria tambahan (opsional) untuk memilih dan menilai kandidat klip.

Tanpa model bahasa AI, hanya kriteria berbasis kata kunci/frasa yang benar-benar diterapkan pada skor.
Bagian brief yang butuh pemahaman makna atau visual (sentimen, proporsi gameplay, gaya editing, dll.)
dilaporkan sebagai 'tidak dinilai', bukan berpura-pura dinilai. Tidak ada aturan khusus campaign."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .summarize import _STOP

MAX_BRIEF = 4000
MAX_TERMS = 30

_AVOID = ("jangan", "hindari", "dilarang", "larangan", "tidak boleh", "tanpa", "don't", "do not", "avoid",
          "never", "no", "prohibited", "forbidden")
_HOOK = ("hook", "pembuka", "opening", "detik pertama", "intro", "awal video")
_PRIORITY = ("prioritas", "utama", "wajib", "harus ada", "must", "priority", "paling penting", "key moment")
# Hal yang tidak bisa dinilai dari teks transkrip saja.
_UNASSESSABLE = re.compile(
    r"proporsi|rasio|persen|\d\s*%|editing|\bedit\b|transisi|efek|musik|\bsfx\b|warna|\bfont\b|overlay|layout|"
    r"resolusi|sentimen|\bnada\b|\btone\b|emosi|suasana|visual|kamera|facecam|durasi video", re.I)
_CUEWORDS = {w for cue in _AVOID + _HOOK + _PRIORITY for w in cue.split()} | {
    "fokus", "focus", "tentang", "mengenai", "konten", "content", "momen", "video", "klip", "clip", "harus",
    "ada", "boleh", "kuat", "bagus", "pada", "saat", "setiap", "semua", "terlalu", "sangat", "banyak", "lebih"}
_SKIP = _STOP | _CUEWORDS


@dataclass
class Brief:
    focus: list[str] = field(default_factory=list)
    priority: list[str] = field(default_factory=list)
    hook: list[str] = field(default_factory=list)
    avoid: list[str] = field(default_factory=list)
    not_assessed: list[str] = field(default_factory=list)   # baris yang tidak bisa dinilai / tidak dipahami

    def empty(self) -> bool:
        return not (self.focus or self.priority or self.hook or self.avoid)


def _has(low: str, cues) -> bool:
    return any(re.search(r"(?<!\w)" + re.escape(c) + r"(?!\w)", low) for c in cues)


def _add(target: list[str], term: str) -> None:
    term = re.sub(r"\s+", " ", term).strip(" .,:;-–—\"'")
    if len(term) >= 3 and term.lower() not in {t.lower() for t in target} and len(target) < MAX_TERMS:
        target.append(term)


def _names(line: str) -> list[str]:
    """Nama diri: deretan kata berhuruf kapital (bukan kata pertama kalimat)."""
    toks = re.findall(r"[\w'-]+", line)
    out, run = [], []
    for i, t in enumerate(toks):
        if i > 0 and t[0].isupper() and t.lower() not in _SKIP:
            run.append(t)
        else:
            if run:
                out.append(" ".join(run))
            run = []
    if run:
        out.append(" ".join(run))
    return out


def _terms(line: str, strict: bool) -> list[str]:
    """Ekstrak istilah dari satu baris. strict=True (larangan): hanya yang terstruktur/jelas, agar
    kalimat umum ('jangan terlalu panjang') tidak berubah menjadi penalti yang salah."""
    terms = [m.group(1) for m in re.finditer(r'["“”`‘’]([^"“”`‘’]{2,60})["“”`‘’]', line)]
    rest = re.sub(r'["“”`‘’][^"“”`‘’]{2,60}["“”`‘’]', " ", line)
    terms += _names(rest)
    body = rest.split(":", 1)[1] if ":" in rest else rest
    chunks = [c for c in re.split(r",|/|&|\bdan\b|\batau\b|\band\b|\bor\b", body, flags=re.I) if c.strip()]
    structured = ":" in rest or len(chunks) >= 2
    if strict and not structured:
        return terms
    for ch in chunks:
        words = re.findall(r"[\w'-]+", ch)
        while words and words[0].lower() in _SKIP:
            words.pop(0)
        while words and words[-1].lower() in _SKIP:
            words.pop()
        if not words:
            continue
        if len(words) <= 3:
            terms.append(" ".join(words))
        else:
            terms += [w for w in words if len(w) >= 4 and w.lower() not in _SKIP][:4]
    # buang istilah yang hanya memperpanjang istilah lain di baris yang sama ('Sebutkan Brand X' vs 'Brand X')
    return [t for t in terms if not any(u != t and len(u) < len(t) and u.lower() in t.lower() for u in terms)]


def parse_brief(text: str) -> Brief:
    b = Brief()
    text = (text or "").strip()[:MAX_BRIEF]
    for raw in re.split(r"[\n;]+|(?<=[.!?])\s+", text):
        line = re.sub(r"^[\s\-\*•\d\.\)]+", "", raw).strip()
        if len(line) < 3:
            continue
        low = line.lower()
        if _UNASSESSABLE.search(low):
            b.not_assessed.append(line[:140])
            continue
        if _has(low, _AVOID):
            kind, strict = "avoid", True
        elif _has(low, _HOOK):
            kind, strict = "hook", False
        elif _has(low, _PRIORITY):
            kind, strict = "priority", False
        else:
            kind, strict = "focus", False
        before = len(getattr(b, kind))
        for t in _terms(line, strict):
            _add(getattr(b, kind), t)
        if len(getattr(b, kind)) == before:
            b.not_assessed.append(line[:140])
    return b


def _pattern(term: str) -> re.Pattern:
    return re.compile(r"(?<!\w)" + r"\s+".join(re.escape(p) for p in term.lower().split()) + r"(?!\w)")


# Bobot (poin skor 0-100 milik heuristik). Cocok dengan brief harus sungguh menentukan pemilihan;
# larangan harus mendorong klip yang melanggar ke bawah. Istilah ke-2 dst. menambah lebih kecil.
def _f(n): return 0 if n == 0 else min(35 + 8 * (n - 1), 51)          # fokus
def _p(n): return 0 if n == 0 else min(45 + 10 * (n - 1), 65)         # prioritas
def _h(n): return min(15 * n, 30)                                     # hook di segmen pembuka
def _a(n): return 0 if n == 0 else min(70 + 20 * (n - 1), 110)        # larangan


def make_scorer(brief: Brief, segments: list[dict]):
    """Mengembalikan adjust(window) -> (delta_skor, alasan). Pencocokan dihitung sekali per segmen."""
    pats = {k: [(t, _pattern(t)) for t in getattr(brief, k)] for k in ("focus", "priority", "hook", "avoid")}
    hits = {}
    for s in segments:
        low = s["text"].lower()
        hits[id(s)] = {k: {t for t, p in plist if p.search(low)} for k, plist in pats.items()}

    def adjust(window: list[dict]) -> tuple[float, list[str]]:
        got = {k: set() for k in pats}
        for s in window:
            for k, v in hits.get(id(s), {}).items():
                got[k] |= v
        hook = hits.get(id(window[0]), {}).get("hook", set())
        delta = (_f(len(got["focus"])) + _p(len(got["priority"])) + _h(len(hook)) - _a(len(got["avoid"])))
        why = []
        if got["priority"]:
            why.append("Sesuai brief (prioritas): " + ", ".join(sorted(got["priority"])[:4]))
        if got["focus"]:
            why.append("Sesuai brief (fokus): " + ", ".join(sorted(got["focus"])[:4]))
        if hook:
            why.append("Hook sesuai brief di pembuka: " + ", ".join(sorted(hook)[:3]))
        if got["avoid"]:
            why.append("Menyentuh larangan brief: " + ", ".join(sorted(got["avoid"])[:3]))
        return float(delta), why

    return adjust


def application_info(brief: Brief, cands) -> dict:
    """Ringkasan untuk UI: kriteria yang dipakai, yang tidak dinilai, dan berapa klip yang cocok."""
    matched = sum(1 for c in cands if any(r.startswith(("Sesuai brief", "Hook sesuai brief")) for r in c.reasons))
    return {"focus": brief.focus, "priority": brief.priority, "hook": brief.hook, "avoid": brief.avoid,
            "not_assessed": brief.not_assessed, "matched_clips": matched, "total_clips": len(cands)}
