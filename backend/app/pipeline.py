"""Job handlers: analyze (download -> transcribe -> detect) and export (frame -> subtitle -> render)."""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Callable

from . import detect, downloader, framing, media, subtitles, transcribe
from .config import Settings
from .db import DB
from .security import UrlError

Progress = Callable[[float, str], None]


class JobError(RuntimeError):
    """Permanent failure: do not retry."""


_PATH_RE = re.compile(r"/(?:[\w.\-+@]+/)+[\w.\-+@]*")


def scrub(text: str) -> str:
    """Hide absolute server paths (and cap length) before a message reaches the user."""
    return _PATH_RE.sub("<path>", text)[:400]


def transcript_path(cfg: Settings, pid: str) -> Path:
    return cfg.uploads_dir / f"{pid}.transcript.json"


def words_in_range(all_words: list[dict], start: float, end: float) -> list[dict]:
    return [w for w in all_words if start <= (w["start"] + w["end"]) / 2 <= end]


def merge_words(existing: list[dict], transcript_words: list[dict],
                start: float, end: float) -> list[dict]:
    """Keep user-edited words; fill newly exposed ranges from the transcript."""
    kept = [w for w in existing if start <= (w["start"] + w["end"]) / 2 <= end]
    if existing:
        lo, hi = min(w["start"] for w in existing), max(w["end"] for w in existing)
        extra = [w for w in words_in_range(transcript_words, start, end)
                 if (w["start"] + w["end"]) / 2 < lo or (w["start"] + w["end"]) / 2 > hi]
    else:
        extra = words_in_range(transcript_words, start, end)
    return sorted(kept + extra, key=lambda w: w["start"])


def run_analyze(job: dict, db: DB, cfg: Settings, progress: Progress,
                transcriber=transcribe.transcribe_audio) -> None:
    pid = job["project_id"]
    p = db.project(pid)
    if not p:
        raise JobError("Proyek tidak ditemukan.")
    opts = p["options"]
    db.update_project(pid, status="processing", error=None)

    # 1. source file
    if not p["video_path"] or not Path(p["video_path"]).exists():
        if p["source_type"] != "url":
            raise JobError("File video hilang dari server.")
        progress(0.02, "Mengunduh video...")
        try:
            f = downloader.download(p["source_url"], cfg.uploads_dir / pid,
                                    max_mb=cfg.max_upload_mb, max_minutes=cfg.max_video_minutes,
                                    on_progress=lambda x: progress(0.02 + 0.2 * x, "Mengunduh video..."))
        except (downloader.DownloadError, UrlError) as e:
            raise JobError(str(e))
        db.update_project(pid, video_path=str(f))
        p["video_path"] = str(f)
    src = Path(p["video_path"])

    # 2. probe
    progress(0.23, "Memeriksa video...")
    try:
        info = media.probe(src)
    except media.MediaError as e:
        raise JobError(str(e))
    if info["duration"] > cfg.max_video_minutes * 60:
        raise JobError(f"Video melebihi batas {cfg.max_video_minutes} menit.")
    db.update_project(pid, duration=info["duration"], width=info["width"],
                      height=info["height"], has_audio=int(info["has_audio"]))
    if not info["has_audio"]:
        raise JobError("Video tidak memiliki audio, jadi tidak bisa ditranskripsi.")

    # 3. transcript (cached so re-detecting clips is cheap)
    tpath = transcript_path(cfg, pid)
    model = opts.get("whisper_model", cfg.whisper_model)
    if tpath.exists():
        tr = json.loads(tpath.read_text())
    else:
        audio = cfg.tmp_dir / f"{pid}.wav"
        progress(0.25, "Mengekstrak audio...")
        try:
            media.extract_audio(src, audio)
            progress(0.3, f"Transkripsi (model {model})...")
            tr = transcriber(audio, model=model, language=p["language"], models_dir=cfg.models_dir,
                             threads=cfg.whisper_threads, duration=info["duration"],
                             on_progress=lambda x: progress(0.3 + 0.55 * x, f"Transkripsi (model {model})..."))
        except (media.MediaError, transcribe.TranscribeError) as e:
            raise JobError(str(e))
        finally:
            audio.unlink(missing_ok=True)
        tpath.write_text(json.dumps(tr))

    # 4. detect
    progress(0.88, "Mencari momen menarik...")
    all_words = [w for s in tr["segments"] for w in s["words"]]
    target = float(opts.get("clip_seconds", 30))
    brief_text = str(opts.get("brief") or "").strip()      # opsional: tanpa brief, jalurnya persis seperti dulu
    parsed_brief, scorer = None, None
    if brief_text:
        from . import brief as brief_mod
        parsed_brief = brief_mod.parse_brief(brief_text)
        scorer = None if parsed_brief.empty() else brief_mod.make_scorer(parsed_brief, tr["segments"])
    cands = detect.detect_clips(tr["segments"], target=target,
                                max_clips=min(int(opts.get("max_clips", 5)), cfg.max_clips), score_adjust=scorer)
    if parsed_brief is not None or "brief_info" in opts:
        new_opts = {k: v for k, v in opts.items() if k != "brief_info"}
        if parsed_brief is not None:
            new_opts["brief_info"] = brief_mod.application_info(parsed_brief, cands)
        db.update_project(pid, options=new_opts)
    db.delete_clips(pid)
    for c in cands:
        db.add_clip(pid, start=c.start, end=c.end, score=c.score, title=c.title, reasons=c.reasons,
                    words=words_in_range(all_words, c.start, c.end),
                    aspect=opts.get("aspect", "9:16"), preset=opts.get("preset", "classic_white"),
                    blur_bg=opts.get("blur_bg", False))
    note = None if cands else "Tidak ada ucapan yang cukup untuk dijadikan klip."
    db.update_project(pid, status="ready", error=None, note=note,
                      language=tr.get("language", p["language"]))
    progress(1.0, "Selesai")


def run_export(job: dict, db: DB, cfg: Settings, progress: Progress) -> None:
    clip = db.clip(job["clip_id"])
    if not clip:
        raise JobError("Klip tidak ditemukan.")
    p = db.project(clip["project_id"])
    src = Path(p["video_path"] or "")
    if not src.exists():
        raise JobError("Video sumber sudah dihapus dari server.")
    db.update_clip(clip["id"], export_status="processing", export_error=None)
    start, end = clip["start"], clip["end"]
    sw, sh = p["width"], p["height"]
    W, H = media.OUT_SIZES[clip["aspect"]]
    needs_crop = abs(sw / sh - W / H) >= 0.01

    keyframes, note = None, ""
    crop_x = clip["crop_x"] if clip["crop_x"] is not None else 0.5
    if needs_crop and not clip["blur_bg"] and clip["crop_x"] is None:
        progress(0.05, "Mendeteksi wajah...")
        keyframes, note = framing.face_track(src, start, end, cfg.cascade_path)
    elif needs_crop and not clip["blur_bg"]:
        note = "Posisi crop diatur manual."

    ass_path = None
    words = [{**w, "start": w["start"] - start, "end": w["end"] - start}
             for w in clip["words"] if start <= (w["start"] + w["end"]) / 2 <= end]
    if words and clip.get("subtitles", True):
        ass_path = cfg.tmp_dir / f"{clip['id']}.ass"
        ass_path.write_text(subtitles.build_ass(words, clip["aspect"], clip["preset"], clip["style"]))

    out = cfg.exports_dir / f"{clip['id']}.mp4"
    tmp_out = cfg.exports_dir / f"{clip['id']}.part.mp4"
    try:
        progress(0.1, "Merender video...")
        media.render_clip(src, tmp_out, start, end, aspect=clip["aspect"], src_w=sw, src_h=sh,
                          crop_x=crop_x, keyframes=keyframes or None, blur_bg=clip["blur_bg"],
                          ass_path=ass_path, normalize=clip["normalize"],
                          has_audio=bool(p["has_audio"]),
                          on_progress=lambda x: progress(0.1 + 0.88 * x, "Merender video..."))
        tmp_out.replace(out)
    except media.MediaError as e:
        tmp_out.unlink(missing_ok=True)
        raise JobError(str(e))
    finally:
        if ass_path:
            ass_path.unlink(missing_ok=True)
    db.update_clip(clip["id"], export_status="done", export_path=str(out), export_note=note)
    progress(1.0, "Selesai")


def on_final_failure(job: dict, msg: str, db: DB) -> None:
    if job["kind"] == "analyze":
        db.update_project(job["project_id"], status="failed", error=msg)
    elif job["kind"] == "export" and job.get("clip_id"):
        db.update_clip(job["clip_id"], export_status="failed", export_error=msg)


def delete_project_files(db: DB, cfg: Settings, pid: str) -> None:
    p = db.project(pid)
    if p:
        for c in db.clips(pid):
            if c["export_path"]:
                Path(c["export_path"]).unlink(missing_ok=True)
    shutil.rmtree(cfg.uploads_dir / pid, ignore_errors=True)
    for f in cfg.uploads_dir.glob(f"{pid}.*"):
        f.unlink(missing_ok=True)
    db.delete_project(pid)


def cleanup_old(db: DB, cfg: Settings) -> int:
    cutoff = time.time() - cfg.retention_days * 86400
    old = db.old_projects(cutoff)
    for p in old:
        delete_project_files(db, cfg, p["id"])
    for f in cfg.tmp_dir.glob("*"):
        if f.is_file() and f.stat().st_mtime < time.time() - 86400:
            f.unlink(missing_ok=True)
    return len(old)
