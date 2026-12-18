"""Clipper Studio API (FastAPI). Serves the built frontend from ./static when present."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import pipeline, security, subtitles, transcribe
from .summarize import summarize_words
from .config import load_settings
from .db import DB
from .jobs import JobRunner
from .media import OUT_SIZES

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("clipper")
UPLOAD_CHUNK = max(128 * 1024, int(os.environ.get("UPLOAD_CHUNK_BYTES", 4 * 1024 * 1024)))
MAX_CHUNK = 16 * 1024 * 1024
MAX_PENDING_UPLOADS = 5

cfg = load_settings()
db = DB(cfg.db_path)
runner = JobRunner(db, cfg)
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
LANGS = {"auto", "id", "en"}
_fails: dict[str, deque] = defaultdict(deque)
_setup_lock = threading.Lock()


def _housekeeping() -> None:
    while True:
        try:
            pipeline.cleanup_old(db, cfg)
        except Exception:
            pass
        time.sleep(6 * 3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    runner.start()
    threading.Thread(target=_housekeeping, daemon=True).start()
    yield
    runner.stop()


app = FastAPI(title="Clipper Studio", version="0.1.0", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    started = time.time()
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Clipper"] = "1"   # lets the frontend tell app responses from proxy responses
    path = request.url.path
    if path.startswith("/api/uploads") or path == "/api/projects/upload":
        log.info("%s %s -> %s in %.1fs (content-length=%s)", request.method, path.split("?")[0],
                 resp.status_code, time.time() - started, request.headers.get("content-length", "?"))
    return resp


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, headers={"X-Clipper": "1"},
                        content={"detail": "Terjadi kesalahan internal di server. Detailnya ada di log server."})


# ---------------- auth ----------------
def current_user(request: Request) -> dict:
    h = request.headers.get("authorization", "")
    sub = security.read_token(cfg.secret_key, h[7:], "api") if h.lower().startswith("bearer ") else None
    user = db.user(int(sub)) if sub else None
    if not user:
        raise HTTPException(401, "Belum login atau sesi berakhir.")
    return user


class Credentials(BaseModel):
    username: str
    password: str = Field(min_length=8, max_length=200)


def _token(uid: int) -> str:
    return security.make_token(cfg.secret_key, str(uid), "api", cfg.token_ttl_hours * 3600)


@app.get("/api/auth/status")
def auth_status():
    return {"setup_required": db.count_users() == 0}


@app.post("/api/auth/setup")
def auth_setup(body: Credentials):
    if not USERNAME_RE.match(body.username):
        raise HTTPException(422, "Username 3-32 karakter: huruf, angka, _ . -")
    with _setup_lock:
        if db.count_users() > 0:
            raise HTTPException(403, "Akun pemilik sudah dibuat.")
        uid = db.create_user(body.username, security.hash_password(body.password))
    return {"token": _token(uid)}


@app.post("/api/auth/login")
def auth_login(body: Credentials, request: Request):
    key = f"{request.client.host if request.client else '?'}|{body.username.lower()}"
    q = _fails[key]
    now = time.time()
    while q and now - q[0] > 300:
        q.popleft()
    if len(q) >= 5:
        raise HTTPException(429, "Terlalu banyak percobaan. Coba lagi dalam beberapa menit.")
    user = db.user_by_name(body.username)
    # verify against a dummy hash when the user is unknown to keep timing similar
    ok = security.verify_password(body.password, user["pw_hash"] if user else _DUMMY)
    if not (user and ok):
        q.append(now)
        raise HTTPException(401, "Username atau password salah.")
    q.clear()
    return {"token": _token(user["id"])}


_DUMMY = security.hash_password("dummy-password-for-timing")


# ---------------- helpers ----------------
def clean_options(raw: dict, base: dict) -> dict:
    o = {**base, **{k: v for k, v in raw.items() if v is not None}}
    try:
        o["clip_seconds"] = max(10, min(int(o["clip_seconds"]), 180))
        o["max_clips"] = max(1, min(int(o["max_clips"]), cfg.max_clips))
    except (TypeError, ValueError):
        raise HTTPException(422, "Durasi/jumlah klip tidak valid.")
    if o["aspect"] not in OUT_SIZES:
        raise HTTPException(422, "Aspect ratio tidak valid.")
    if o["preset"] not in subtitles.PRESETS:
        raise HTTPException(422, "Preset caption tidak valid.")
    if o["language"] not in LANGS:
        raise HTTPException(422, "Bahasa harus auto, id, atau en.")
    if o["whisper_model"] not in transcribe.MODELS:
        raise HTTPException(422, "Model Whisper tidak valid.")
    o["blur_bg"] = bool(o["blur_bg"])
    out = {k: o[k] for k in ("clip_seconds", "max_clips", "aspect", "preset", "language",
                               "whisper_model", "blur_bg")}
    brief = str(o.get("brief") or "").strip()[:4000]       # opsional; kosong = tidak disimpan
    if brief:
        out["brief"] = brief
    return out


def public_clip(c: dict) -> dict:
    d = {k: v for k, v in c.items() if k not in ("export_path", "words")}
    d["has_export"] = c["export_status"] == "done"
    d["word_count"] = len(c["words"])
    d["summary"] = summarize_words(c["words"])
    return d


def public_project(p: dict, with_clips: bool = True) -> dict:
    d = {k: v for k, v in p.items() if k not in ("video_path", "user_id")}
    d["has_video"] = bool(p["video_path"]) and Path(p["video_path"]).exists()
    jobs_ = db.project_jobs(p["id"])
    d["job"] = next((j for j in jobs_ if j["kind"] == "analyze"), None)
    if with_clips:
        d["clips"] = [public_clip(c) for c in db.clips(p["id"])]
    return d


def own_project(pid: str, user: dict) -> dict:
    p = db.project(pid, user["id"])
    if not p:
        raise HTTPException(404, "Proyek tidak ditemukan.")
    return p


def own_clip(cid: str, user: dict) -> tuple[dict, dict]:
    c = db.clip(cid)
    p = db.project(c["project_id"], user["id"]) if c else None
    if not (c and p):
        raise HTTPException(404, "Klip tidak ditemukan.")
    return c, p


def _transcript_words(pid: str) -> list[dict]:
    f = pipeline.transcript_path(cfg, pid)
    if not f.exists():
        return []
    return [w for s in json.loads(f.read_text())["segments"] for w in s["words"]]


# ---------------- dashboard / settings ----------------
@app.get("/api/dashboard")
def dashboard(user: dict = Depends(current_user)):
    return {"stats": db.stats(user["id"]),
            "recent": [public_project(p, with_clips=False) for p in db.projects(user["id"])[:5]],
            "limits": {"max_upload_mb": cfg.max_upload_mb, "max_video_minutes": cfg.max_video_minutes,
                       "max_clips": cfg.max_clips, "retention_days": cfg.retention_days}}


class SettingsIn(BaseModel):
    language: str | None = None
    clip_seconds: int | None = None
    max_clips: int | None = None
    aspect: str | None = None
    preset: str | None = None
    blur_bg: bool | None = None
    whisper_model: str | None = None


@app.get("/api/settings")
def get_settings(user: dict = Depends(current_user)):
    return {"settings": db.get_settings(user["id"]), "presets": list(subtitles.PRESETS),
            "models": list(transcribe.MODELS), "aspects": list(OUT_SIZES)}


@app.put("/api/settings")
def put_settings(body: SettingsIn, user: dict = Depends(current_user)):
    merged = clean_options(body.model_dump(exclude_none=True), db.get_settings(user["id"]))
    return {"settings": db.set_settings(user["id"], merged)}


# ---------------- projects ----------------
class UrlIn(BaseModel):
    url: str
    language: str | None = None
    clip_seconds: int | None = None
    max_clips: int | None = None
    aspect: str | None = None
    preset: str | None = None
    blur_bg: bool | None = None
    whisper_model: str | None = None
    brief: str | None = Field(None, max_length=4000)


@app.post("/api/projects/url")
def create_from_url(body: UrlIn, user: dict = Depends(current_user)):
    try:
        url = security.validate_url(body.url)
    except security.UrlError as e:
        raise HTTPException(422, str(e))
    opts = clean_options(body.model_dump(exclude={"url"}), db.get_settings(user["id"]))
    pid = db.create_project(user["id"], title=url[:80], source_type="url", source_url=url,
                            language=opts["language"], options=opts)
    runner.submit(pid, "analyze")
    return public_project(db.project(pid))


@app.post("/api/projects/upload")
async def create_from_upload(
        file: UploadFile = File(...), language: str | None = Form(None),
        clip_seconds: int | None = Form(None), max_clips: int | None = Form(None),
        aspect: str | None = Form(None), preset: str | None = Form(None),
        blur_bg: bool | None = Form(None), whisper_model: str | None = Form(None),
        user: dict = Depends(current_user)):
    name = security.safe_filename(file.filename or "video.mp4")
    ext = Path(name).suffix
    if ext not in security.ALLOWED_EXT:
        raise HTTPException(422, "Format harus MP4, MOV, atau WEBM.")
    opts = clean_options({"language": language, "clip_seconds": clip_seconds, "max_clips": max_clips,
                          "aspect": aspect, "preset": preset, "blur_bg": blur_bg,
                          "whisper_model": whisper_model}, db.get_settings(user["id"]))
    limit = cfg.max_upload_mb * 1024 * 1024
    tmp = cfg.tmp_dir / f"upload-{uuid.uuid4().hex}{ext}"
    size = 0
    try:
        with open(tmp, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"File melebihi batas {cfg.max_upload_mb} MB.")
                out.write(chunk)
        if size == 0 or security.sniff_container(tmp) is None:
            raise HTTPException(422, "Isi file bukan video MP4/MOV/WEBM yang valid.")
        pid = db.create_project(user["id"], title=Path(name).stem[:80], source_type="upload",
                                language=opts["language"], options=opts)
        dest = cfg.uploads_dir / f"{pid}{ext}"
        shutil.move(str(tmp), dest)
    finally:
        tmp.unlink(missing_ok=True)
    db.update_project(pid, video_path=str(dest))
    runner.submit(pid, "analyze")
    return public_project(db.project(pid))


# ---------------- resumable chunked upload ----------------
# Why: one big multipart POST can be cut by proxies/tunnels or flaky mobile data. Small PUT
# chunks can be retried, resumed from the server's offset, and shrunk if a proxy rejects them.
_UID_RE = re.compile(r"^[a-f0-9]{32}$")
_up_lock = threading.Lock()


def _up_paths(uid: str) -> tuple[Path, Path, Path]:
    return (cfg.tmp_dir / f"up-{uid}.json", cfg.tmp_dir / f"up-{uid}.part",
            cfg.tmp_dir / f"up-{uid}.done")


def _up_delete(uid: str) -> None:
    for f in _up_paths(uid):
        f.unlink(missing_ok=True)


def _up_load(uid: str, user: dict) -> tuple[dict, Path]:
    if not _UID_RE.match(uid):
        raise HTTPException(404, "Sesi upload tidak ditemukan.")
    meta_p, part_p, _ = _up_paths(uid)
    if not (meta_p.exists() and part_p.exists()):
        raise HTTPException(404, "Sesi upload tidak ditemukan atau sudah kedaluwarsa. Mulai ulang upload.")
    meta = json.loads(meta_p.read_text())
    if meta["user_id"] != user["id"]:
        raise HTTPException(404, "Sesi upload tidak ditemukan.")
    return meta, part_p


def _purge_stale_uploads() -> None:
    for m in cfg.tmp_dir.glob("up-*.json"):
        try:
            if time.time() - json.loads(m.read_text()).get("created", 0) > 6 * 3600:
                _up_delete(m.stem[3:])
        except Exception:
            m.unlink(missing_ok=True)


class UploadInit(BaseModel):
    filename: str = Field(max_length=300)
    size: int = Field(ge=1)
    language: str | None = None
    clip_seconds: int | None = None
    max_clips: int | None = None
    aspect: str | None = None
    preset: str | None = None
    blur_bg: bool | None = None
    whisper_model: str | None = None
    brief: str | None = Field(None, max_length=4000)


@app.post("/api/uploads")
def upload_init(body: UploadInit, user: dict = Depends(current_user)):
    name = security.safe_filename(body.filename)
    ext = Path(name).suffix
    if ext not in security.ALLOWED_EXT:
        raise HTTPException(422, "Format harus MP4, MOV, atau WEBM.")
    if body.size > cfg.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File {body.size / 1048576:.0f} MB melebihi batas {cfg.max_upload_mb} MB.")
    opts = clean_options(body.model_dump(exclude={"filename", "size"}), db.get_settings(user["id"]))
    _purge_stale_uploads()
    mine = sum(1 for m in cfg.tmp_dir.glob("up-*.json")
               if json.loads(m.read_text()).get("user_id") == user["id"])
    if mine >= MAX_PENDING_UPLOADS:
        raise HTTPException(429, "Terlalu banyak upload yang belum selesai. Tunggu atau coba lagi nanti.")
    uid = uuid.uuid4().hex
    meta_p, part_p, _ = _up_paths(uid)
    part_p.write_bytes(b"")
    meta_p.write_text(json.dumps({"user_id": user["id"], "name": name, "size": body.size,
                                  "opts": opts, "created": time.time()}))
    log.info("upload start id=%s size=%.1fMB ext=%s", uid[:8], body.size / 1048576, ext)
    return {"upload_id": uid, "offset": 0, "chunk_size": UPLOAD_CHUNK}


@app.get("/api/uploads/{uid}")
def upload_status(uid: str, user: dict = Depends(current_user)):
    meta, part_p = _up_load(uid, user)
    return {"offset": part_p.stat().st_size, "size": meta["size"]}


@app.put("/api/uploads/{uid}")
async def upload_chunk(uid: str, offset: int, request: Request, user: dict = Depends(current_user)):
    meta, part_p = _up_load(uid, user)
    cl = request.headers.get("content-length", "")
    if cl.isdigit() and int(cl) > MAX_CHUNK:
        raise HTTPException(413, "Potongan upload terlalu besar.")
    data = await request.body()
    if not data or len(data) > MAX_CHUNK:
        raise HTTPException(422, "Potongan upload kosong atau terlalu besar.")
    with _up_lock:
        cur = part_p.stat().st_size
        if offset != cur:   # client and server disagree: tell the client where to resume
            return JSONResponse(status_code=409, headers={"X-Clipper": "1"},
                                content={"detail": "Posisi upload tidak cocok, melanjutkan dari posisi server.",
                                         "offset": cur})
        if cur + len(data) > meta["size"]:
            raise HTTPException(422, "Data melebihi ukuran file yang dideklarasikan.")
        with open(part_p, "ab") as f:
            f.write(data)
        new = cur + len(data)
    return {"offset": new}


@app.post("/api/uploads/{uid}/complete")
def upload_complete(uid: str, user: dict = Depends(current_user)):
    if _UID_RE.match(uid):   # idempotent: a retried 'complete' after a lost response returns the same project
        done = _up_paths(uid)[2]
        if done.exists():
            p = db.project(done.read_text().strip(), user["id"])
            if p:
                return public_project(p)
    meta, part_p = _up_load(uid, user)
    got = part_p.stat().st_size
    if got != meta["size"]:
        raise HTTPException(409, f"Upload belum lengkap ({got} dari {meta['size']} byte).")
    if security.sniff_container(part_p) is None:
        _up_delete(uid)
        raise HTTPException(422, "Isi file bukan video MP4/MOV/WEBM yang valid.")
    opts, ext = meta["opts"], Path(meta["name"]).suffix
    pid = db.create_project(user["id"], title=Path(meta["name"]).stem[:80], source_type="upload",
                            language=opts["language"], options=opts)
    dest = cfg.uploads_dir / f"{pid}{ext}"
    shutil.move(str(part_p), dest)
    _up_paths(uid)[0].unlink(missing_ok=True)
    _up_paths(uid)[2].write_text(pid)
    db.update_project(pid, video_path=str(dest))
    runner.submit(pid, "analyze")
    log.info("upload complete id=%s project=%s size=%.1fMB", uid[:8], pid, meta["size"] / 1048576)
    return public_project(db.project(pid))


@app.delete("/api/uploads/{uid}")
def upload_cancel(uid: str, user: dict = Depends(current_user)):
    _up_load(uid, user)
    _up_delete(uid)
    log.info("upload cancelled id=%s", uid[:8])
    return {"ok": True}


@app.get("/api/projects")
def list_projects(user: dict = Depends(current_user)):
    return {"projects": [public_project(p) for p in db.projects(user["id"])]}


@app.get("/api/projects/{pid}")
def get_project(pid: str, user: dict = Depends(current_user)):
    return public_project(own_project(pid, user))


@app.delete("/api/projects/{pid}")
def delete_project(pid: str, user: dict = Depends(current_user)):
    own_project(pid, user)
    pipeline.delete_project_files(db, cfg, pid)
    return {"ok": True}


class RedetectIn(BaseModel):
    clip_seconds: int = Field(ge=10, le=180)
    max_clips: int = Field(ge=1, le=20)
    brief: str | None = Field(None, max_length=4000)


@app.post("/api/projects/{pid}/redetect")
def redetect(pid: str, body: RedetectIn, user: dict = Depends(current_user)):
    p = own_project(pid, user)
    if p["status"] == "processing":
        raise HTTPException(409, "Proyek sedang diproses.")
    opts = {**p["options"], "clip_seconds": body.clip_seconds,
            "max_clips": min(body.max_clips, cfg.max_clips)}
    if body.brief is not None:   # None = biarkan brief lama; "" = hapus brief
        new_brief = body.brief.strip()[:4000]
        opts = {k: v for k, v in opts.items() if k != "brief"}
        if new_brief:
            opts["brief"] = new_brief
    db.update_project(pid, options=opts, status="queued", error=None)
    runner.submit(pid, "analyze")
    return public_project(db.project(pid))


@app.post("/api/jobs/{jid}/retry")
def retry_job(jid: int, user: dict = Depends(current_user)):
    j = db.job(jid)
    if not j:
        raise HTTPException(404, "Job tidak ditemukan.")
    own_project(j["project_id"], user)
    if not runner.retry(jid):
        raise HTTPException(409, "Hanya job yang gagal yang bisa diulang.")
    if j["kind"] == "analyze":
        db.update_project(j["project_id"], status="queued", error=None)
    elif j["clip_id"]:
        db.update_clip(j["clip_id"], export_status="queued", export_error=None)
    return {"ok": True}


@app.get("/api/jobs/{jid}")
def get_job(jid: int, user: dict = Depends(current_user)):
    j = db.job(jid)
    if not j:
        raise HTTPException(404, "Job tidak ditemukan.")
    own_project(j["project_id"], user)
    return j


# ---------------- clips ----------------
@app.get("/api/clips/{cid}")
def get_clip(cid: str, user: dict = Depends(current_user)):
    c, p = own_clip(cid, user)
    st = subtitles.resolve_style(c["preset"], c["style"])
    lines = []
    for g in subtitles.group_words(c["words"], st.words_per_line):
        i0 = c["words"].index(g[0])
        lines.append({"i0": i0, "i1": i0 + len(g) - 1, "text": " ".join(w["w"] for w in g),
                      "start": g[0]["start"] - c["start"], "end": g[-1]["end"] - c["start"]})
    job = next((j for j in db.project_jobs(p["id"]) if j["kind"] == "export" and j["clip_id"] == cid), None)
    resolved = {k: getattr(st, k) for k in st.__dataclass_fields__}
    return {**public_clip(c), "lines": lines, "export_job": job, "resolved_style": resolved,
            "source": {"duration": p["duration"], "width": p["width"], "height": p["height"]}}


class ClipPatch(BaseModel):
    start: float | None = None
    end: float | None = None
    title: str | None = Field(None, max_length=120)
    aspect: str | None = None
    preset: str | None = None
    style: dict | None = None
    crop_x: float | None = Field(None, ge=0, le=1)
    auto_crop: bool | None = None   # true -> clear manual crop (use face detection)
    blur_bg: bool | None = None
    normalize: bool | None = None
    subtitles: bool | None = None


def _invalidate_export(c: dict) -> dict:
    if c["export_path"]:
        Path(c["export_path"]).unlink(missing_ok=True)
    return {"export_status": "none", "export_path": None, "export_error": None, "export_note": None}


@app.patch("/api/clips/{cid}")
def patch_clip(cid: str, body: ClipPatch, user: dict = Depends(current_user)):
    c, p = own_clip(cid, user)
    f: dict = {}
    if body.aspect is not None:
        if body.aspect not in OUT_SIZES:
            raise HTTPException(422, "Aspect ratio tidak valid.")
        f["aspect"] = body.aspect
    if body.preset is not None:
        if body.preset not in subtitles.PRESETS:
            raise HTTPException(422, "Preset caption tidak valid.")
        f["preset"] = body.preset
    if body.style is not None:
        st = subtitles.resolve_style(f.get("preset", c["preset"]), body.style)
        f["style"] = {k: getattr(st, k) for k in body.style if k in st.__dataclass_fields__}
    if body.title is not None:
        f["title"] = body.title
    if body.crop_x is not None:
        f["crop_x"] = body.crop_x
    if body.auto_crop:
        f["crop_x"] = None
    if body.blur_bg is not None:
        f["blur_bg"] = body.blur_bg
    if body.normalize is not None:
        f["normalize"] = body.normalize
    if body.subtitles is not None:
        f["subtitles"] = body.subtitles
    if body.start is not None or body.end is not None:
        s = body.start if body.start is not None else c["start"]
        e = body.end if body.end is not None else c["end"]
        if not (0 <= s < e <= (p["duration"] or 0) + 0.01):
            raise HTTPException(422, "Rentang waktu di luar durasi video.")
        if not 1 <= e - s <= 180:
            raise HTTPException(422, "Durasi klip harus 1-180 detik.")
        f["start"], f["end"] = s, e
        f["words"] = pipeline.merge_words(c["words"], _transcript_words(p["id"]), s, e)
    if f:
        f.update(_invalidate_export(c))
        db.update_clip(cid, **f)
    return get_clip(cid, user)


class CaptionLine(BaseModel):
    i0: int = Field(ge=0)
    i1: int = Field(ge=0)
    text: str = Field(max_length=300)


class CaptionsIn(BaseModel):
    lines: list[CaptionLine]


@app.put("/api/clips/{cid}/captions")
def put_captions(cid: str, body: CaptionsIn, user: dict = Depends(current_user)):
    c, _ = own_clip(cid, user)
    words = list(c["words"])
    lines = sorted(body.lines, key=lambda l: l.i0, reverse=True)  # edit from the end
    prev_start = len(words)
    for l in lines:
        if l.i1 < l.i0 or l.i1 >= len(words) or l.i1 >= prev_start:
            raise HTTPException(422, "Indeks baris caption tidak valid.")
        words[l.i0:l.i1 + 1] = subtitles.retext_words(words[l.i0:l.i1 + 1], l.text)
        prev_start = l.i0
    db.update_clip(cid, words=words, **_invalidate_export(c))
    return get_clip(cid, user)


@app.post("/api/clips/{cid}/export")
def export_clip(cid: str, user: dict = Depends(current_user)):
    c, p = own_clip(cid, user)
    if not (p["video_path"] and Path(p["video_path"]).exists()):
        raise HTTPException(409, "Video sumber sudah dihapus dari server.")
    if c["export_path"]:
        Path(c["export_path"]).unlink(missing_ok=True)
    db.update_clip(cid, export_status="queued", export_error=None, export_path=None)
    jid = runner.submit(p["id"], "export", cid)
    return {"job_id": jid}


# ---------------- media (short-lived signed URLs; <video> cannot send headers) ----------------
class MediaTokenIn(BaseModel):
    kind: str = Field(pattern="^(video|export)$")
    id: str


@app.post("/api/media-token")
def media_token(body: MediaTokenIn, user: dict = Depends(current_user)):
    if body.kind == "video":
        own_project(body.id, user)
    else:
        own_clip(body.id, user)
    t = security.make_token(cfg.secret_key, str(user["id"]), f"media:{body.kind}:{body.id}", 3600)
    return {"token": t}


def _media_user(kind: str, rid: str, t: str) -> dict:
    sub = security.read_token(cfg.secret_key, t, f"media:{kind}:{rid}")
    user = db.user(int(sub)) if sub else None
    if not user:
        raise HTTPException(403, "Tautan media tidak valid atau kedaluwarsa.")
    return user


@app.get("/api/media/video/{pid}")
def media_video(pid: str, t: str = Query(...)):
    user = _media_user("video", pid, t)
    p = own_project(pid, user)
    if not (p["video_path"] and Path(p["video_path"]).exists()):
        raise HTTPException(404, "Video tidak tersedia.")
    return FileResponse(p["video_path"], media_type="video/mp4" if p["video_path"].endswith(("mp4", "mov")) else "video/webm")


@app.get("/api/media/export/{cid}")
def media_export(cid: str, t: str = Query(...), download: int = 0):
    user = _media_user("export", cid, t)
    c, p = own_clip(cid, user)
    if c["export_status"] != "done" or not c["export_path"] or not Path(c["export_path"]).exists():
        raise HTTPException(404, "Hasil ekspor belum tersedia.")
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", c["title"] or "clip")[:40].strip("_") or "clip"
    name = f"{safe}_{c['aspect'].replace(':', 'x')}.mp4"
    return FileResponse(c["export_path"], media_type="video/mp4",
                        filename=name if download else None,
                        content_disposition_type="attachment" if download else "inline")


@app.get("/api/health")
def health():
    import shutil as sh
    assets = None
    idx = Path(__file__).resolve().parent.parent / "static" / "index.html"
    if idx.exists():
        assets = re.findall(r'/assets/[^"\']+', idx.read_text())
    from importlib import metadata
    versions = {}
    for pkg in ("faster-whisper", "ctranslate2", "onnxruntime", "numpy", "huggingface-hub", "av", "opencv-python-headless"):
        try:
            versions[pkg] = metadata.version(pkg)
        except Exception:
            versions[pkg] = None
    return {"ok": True, "ffmpeg": bool(sh.which("ffmpeg")), "yt_dlp": bool(sh.which("yt-dlp")),
            "frontend_assets": assets, "versions": versions}


# ---------------- frontend ----------------
_static = Path(__file__).resolve().parent.parent / "static"
if _static.exists():
    app.mount("/", StaticFiles(directory=_static, html=True), name="static")
