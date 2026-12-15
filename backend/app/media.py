"""FFmpeg / ffprobe wrappers. All commands are argument lists (no shell)."""
from __future__ import annotations

import json
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

OUT_SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}


import os as _os

# Filter ucapan sebelum Whisper: buang dengung <80 Hz dan desis >7,6 kHz, ratakan suara pelan.
# Murah di CPU. WHISPER_TUNING=off mematikannya (untuk membandingkan hasil).
AUDIO_FILTER = ("highpass=f=80,lowpass=f=7600,dynaudnorm=f=250:g=15:m=10"
                if _os.environ.get("WHISPER_TUNING", "on").lower() != "off" else "anull")


class MediaError(RuntimeError):
    pass


def probe(path: Path) -> dict:
    cmd = ["ffprobe", "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", str(path)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise MediaError("ffprobe tidak terpasang di server.")
    except subprocess.TimeoutExpired:
        raise MediaError("ffprobe timeout.")
    if r.returncode != 0:
        raise MediaError("File video tidak bisa dibaca / rusak.")
    info = json.loads(r.stdout or "{}")
    vs = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if not vs:
        raise MediaError("File tidak berisi stream video.")
    has_audio = any(s.get("codec_type") == "audio" for s in info["streams"])
    duration = float(info.get("format", {}).get("duration") or vs.get("duration") or 0)
    if duration <= 0:
        raise MediaError("Durasi video tidak terbaca.")
    return {"duration": duration, "width": int(vs["width"]), "height": int(vs["height"]),
            "has_audio": has_audio}


def extract_audio(src: Path, dst: Path) -> None:
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-af", AUDIO_FILTER, "-ac", "1",
           "-ar", "16000", "-c:a", "pcm_s16le", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        raise MediaError("Gagal mengekstrak audio: " + r.stderr[-300:])


def _even(v: float) -> int:
    return max(2, int(v) // 2 * 2)


def crop_geometry(sw: int, sh: int, aspect: str) -> tuple[int, int]:
    """Crop window (w, h) inside the source that matches the target aspect."""
    W, H = OUT_SIZES[aspect]
    tr = W / H
    if sw / sh > tr:
        return _even(sh * tr), _even(sh)
    return _even(sw), _even(sw / tr)


def x_expression(keyframes: list[tuple[float, float]]) -> str:
    """Piecewise-linear x(t) (pixels) as an ffmpeg expression. keyframes = [(t, x)]."""
    if not keyframes:
        return "0"
    kf = sorted(keyframes)
    if len(kf) == 1:
        return f"{kf[0][1]:.1f}"
    expr = f"{kf[-1][1]:.1f}"
    for i in range(len(kf) - 2, -1, -1):
        (t0, x0), (t1, x1) = kf[i], kf[i + 1]
        dt = max(t1 - t0, 0.001)
        seg = f"{x0:.1f}+({x1 - x0:.1f})*(t-{t0:.3f})/{dt:.3f}"
        expr = f"if(lt(t,{t1:.3f}),{seg},{expr})"
    return f"if(lt(t,{kf[0][0]:.3f}),{kf[0][1]:.1f},{expr})"


def _esc_filter_path(p: str) -> str:
    return p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def build_video_filter(sw: int, sh: int, aspect: str, crop_x: float,
                       keyframes: list[tuple[float, float]] | None,
                       blur_bg: bool, ass_path: Path | None) -> str:
    W, H = OUT_SIZES[aspect]
    cw, ch = crop_geometry(sw, sh, aspect)
    ratio_matches = abs((sw / sh) - (W / H)) < 0.01

    if blur_bg and not ratio_matches:
        # Whole frame fitted in front of a blurred, zoomed copy of itself.
        graph = (
            "split=2[a][b];"
            f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            "boxblur=25:3,eq=brightness=-0.08[bg];"
            f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
            "[bg][fg]overlay=(W-w)/2:(H-h)/2"
        )
    else:
        max_x = max(sw - cw, 0)
        if keyframes:
            pts = [(t, min(max(x - cw / 2, 0), max_x)) for t, x in keyframes]
            xe = x_expression(pts)
        else:
            xe = f"{min(max(crop_x * sw - cw / 2, 0), max_x):.1f}"
        y = max((sh - ch) // 2, 0)
        graph = f"crop=w={cw}:h={ch}:x='{xe}':y={y},scale={W}:{H}:flags=lanczos"
    graph += ",setsar=1"
    if ass_path is not None:
        graph += f",ass='{_esc_filter_path(str(ass_path))}'"
    return graph


def render_clip(src: Path, dst: Path, start: float, end: float, *, aspect: str,
                src_w: int, src_h: int, crop_x: float = 0.5,
                keyframes: list[tuple[float, float]] | None = None,
                blur_bg: bool = False, ass_path: Path | None = None,
                normalize: bool = True, has_audio: bool = True,
                on_progress: Callable[[float], None] | None = None) -> None:
    if aspect not in OUT_SIZES:
        raise MediaError("Aspect ratio tidak didukung.")
    dur = end - start
    if dur <= 0.5:
        raise MediaError("Durasi klip terlalu pendek.")
    vf = build_video_filter(src_w, src_h, aspect, crop_x, keyframes, blur_bg, ass_path)
    cmd = ["ffmpeg", "-y", "-v", "error", "-nostats", "-progress", "pipe:1",
           "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{dur:.3f}",
           "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    if has_audio:
        if normalize:
            cmd += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
        cmd += ["-c:a", "aac", "-b:a", "160k", "-ar", "48000"]
    else:
        cmd += ["-an"]
    cmd.append(str(dst))

    timeout = max(180.0, dur * 30)
    began = time.time()
    with tempfile.TemporaryFile(mode="w+") as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True)
        try:
            for line in proc.stdout:  # type: ignore[union-attr]
                if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                    try:
                        sec = int(line.split("=")[1]) / 1_000_000
                        if on_progress:
                            on_progress(min(sec / dur, 0.99))
                    except ValueError:
                        pass
                if time.time() - began > timeout:
                    proc.kill()
                    raise MediaError("Render melebihi batas waktu.")
            proc.wait()
        finally:
            if proc.poll() is None:
                proc.kill()
            if proc.stdout:
                proc.stdout.close()
        if proc.returncode != 0:
            err.seek(0)
            dst.unlink(missing_ok=True)
            raise MediaError("FFmpeg gagal: " + err.read()[-400:])
    if on_progress:
        on_progress(1.0)
