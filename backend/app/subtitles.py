"""ASS subtitle generation with six caption presets and word highlighting."""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .media import OUT_SIZES

FONT = "DejaVu Sans"  # free (Bitstream Vera licence); install fonts-dejavu-core


@dataclass(frozen=True)
class Style:
    size_pct: float = 5.0        # font size as % of video height
    primary: str = "#FFFFFF"
    highlight: str = "#FFD400"
    outline: str = "#000000"
    outline_w: float = 3.0
    shadow: float = 1.0
    bold: bool = True
    uppercase: bool = False
    box: bool = False            # opaque background box
    mode: str = "none"           # none | word | karaoke
    words_per_line: int = 4
    position: str = "bottom"     # top | middle | bottom
    margin_pct: float = 12.0
    x_pct: float | None = None
    y_pct: float | None = None     # distance from the anchored edge, % of height


PRESETS: dict[str, Style] = {
    "classic_white": Style(),
    "bold_yellow": Style(primary="#FFE600", size_pct=5.6, outline_w=4.0, uppercase=True,
                         words_per_line=3),
    "modern_minimal": Style(size_pct=4.2, bold=False, outline_w=0.0, shadow=0.0, box=True,
                            words_per_line=6),
    "karaoke": Style(mode="karaoke", highlight="#8B5CF6", size_pct=5.2, words_per_line=4),
    "tiktok": Style(mode="word", highlight="#25F4EE", size_pct=6.0, outline_w=4.5,
                    uppercase=True, words_per_line=3, position="middle", margin_pct=18.0),
    "podcast": Style(size_pct=4.4, box=True, outline_w=0.0, shadow=0.0, bold=False,
                     words_per_line=7, margin_pct=8.0, mode="word", highlight="#C4B5FD"),
}


def _bgr(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        h = "FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def resolve_style(preset: str, overrides: dict | None) -> Style:
    base = PRESETS.get(preset, PRESETS["classic_white"])
    if not overrides:
        return base
    allowed = {k: v for k, v in overrides.items() if k in Style.__dataclass_fields__}
    clean: dict = {}
    for k, v in allowed.items():
        if k in ("size_pct", "margin_pct", "outline_w", "shadow", "x_pct", "y_pct"):
            clean[k] = max(0.0, min(float(v), 100.0 if k in ("x_pct", "y_pct") else 30.0))
        elif k == "words_per_line":
            clean[k] = max(1, min(int(v), 10))
        elif k in ("primary", "highlight", "outline"):
            clean[k] = str(v)
        elif k == "position" and v in ("top", "middle", "bottom"):
            clean[k] = v
        elif k == "mode" and v in ("none", "word", "karaoke"):
            clean[k] = v
        elif k in ("bold", "uppercase", "box"):
            clean[k] = bool(v)
    return replace(base, **clean)


def _ts(sec: float) -> str:
    sec = max(sec, 0.0)
    cs = int(round(sec * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _clean(text: str, upper: bool) -> str:
    t = text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ").strip()
    return t.upper() if upper else t


def group_words(words: list[dict], per_line: int, max_chars: int = 28,
                max_gap: float = 0.9) -> list[list[dict]]:
    groups: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        too_long = cur and len(" ".join(x["w"] for x in cur + [w])) > max_chars
        gap = cur and (w["start"] - cur[-1]["end"] > max_gap)
        if cur and (len(cur) >= per_line or too_long or gap):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    return groups


def retext_words(words: list[dict], new_text: str) -> list[dict]:
    """Apply an edited caption line to a run of timed words.
    Same word count -> replace in place. Otherwise spread the new words
    evenly across the original time span."""
    tokens = new_text.split()
    if not words or not tokens:
        return []
    if len(tokens) == len(words):
        return [{**w, "w": t} for w, t in zip(words, tokens)]
    start, end = words[0]["start"], words[-1]["end"]
    step = (end - start) / len(tokens)
    return [{"w": t, "start": start + i * step, "end": start + (i + 1) * step}
            for i, t in enumerate(tokens)]


def build_ass(words: list[dict], aspect: str, preset: str = "classic_white",
              overrides: dict | None = None) -> str:
    """words: [{'w','start','end'}] with times relative to the clip start."""
    st = resolve_style(preset, overrides)
    W, H = OUT_SIZES[aspect]
    size = max(12, int(H * st.size_pct / 100))
    margin = int(H * st.margin_pct / 100)
    align = 5 if st.x_pct is not None and st.y_pct is not None else {"top": 8, "middle": 5, "bottom": 2}[st.position]
    border_style = 3 if st.box else 1
    back = _bgr("#000000", 0x70) if st.box else _bgr("#000000", 0x80)
    outline_c = back if st.box else _bgr(st.outline)
    outline_w = 10 if st.box else st.outline_w

    # \kf sweeps from SecondaryColour (unsung) to PrimaryColour (sung).
    if st.mode == "karaoke":
        prim_c, sec_c = _bgr(st.highlight), _bgr(st.primary)
    else:
        prim_c, sec_c = _bgr(st.primary), _bgr(st.highlight)

    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,"
        "BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,"
        "BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        f"Style: Default,{FONT},{size},{prim_c},{sec_c},"
        f"{outline_c},{back},{-1 if st.bold else 0},0,0,0,100,100,0,0,{border_style},"
        f"{outline_w},{st.shadow},{align},60,60,{margin},1",
        "", "[Events]",
        "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]
    ev = "Dialogue: 0,{},{},Default,,0,0,0,,{}"
    hl = _bgr(st.highlight)
    base = _bgr(st.primary)

    for g in group_words([w for w in words if w["w"].strip()], st.words_per_line):
        g_start, g_end = g[0]["start"], g[-1]["end"]
        if st.mode == "karaoke":
            parts = []
            for w in g:
                cs = max(1, int(round((w["end"] - w["start"]) * 100)))
                parts.append(f"{{\\kf{cs}}}{_clean(w['w'], st.uppercase)}")
            lines.append(ev.format(_ts(g_start), _ts(g_end), " ".join(parts)))
        elif st.mode == "word":
            for i, active in enumerate(g):
                s = active["start"]
                e = g[i + 1]["start"] if i + 1 < len(g) else active["end"]
                e = max(e, s + 0.05)
                parts = []
                for j, w in enumerate(g):
                    t = _clean(w["w"], st.uppercase)
                    parts.append(f"{{\\c{hl}}}{t}{{\\c{base}}}" if i == j else t)
                lines.append(ev.format(_ts(s), _ts(e), " ".join(parts)))
        else:
            text = " ".join(_clean(w["w"], st.uppercase) for w in g)
            lines.append(ev.format(_ts(g_start), _ts(g_end), text))
    return "\n".join(lines) + "\n"
