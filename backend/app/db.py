"""SQLite storage (stdlib). One short-lived connection per call; WAL mode."""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, pw_hash TEXT NOT NULL, created_at REAL);
CREATE TABLE IF NOT EXISTS settings(
  user_id INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS projects(
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, title TEXT, source_type TEXT, source_url TEXT,
  video_path TEXT, duration REAL, width INTEGER, height INTEGER, has_audio INTEGER DEFAULT 1,
  language TEXT, options TEXT, status TEXT DEFAULT 'queued', error TEXT, note TEXT,
  created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS clips(
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  start REAL, "end" REAL, score REAL, title TEXT, reasons TEXT, words TEXT,
  aspect TEXT DEFAULT '9:16', preset TEXT DEFAULT 'classic_white', style TEXT DEFAULT '{}',
  crop_x REAL, blur_bg INTEGER DEFAULT 0, normalize INTEGER DEFAULT 1,
  export_status TEXT DEFAULT 'none', export_path TEXT, export_error TEXT, export_note TEXT,
  created_at REAL);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, project_id TEXT NOT NULL, kind TEXT NOT NULL, clip_id TEXT,
  status TEXT DEFAULT 'queued', attempts INTEGER DEFAULT 0, progress REAL DEFAULT 0,
  message TEXT, error TEXT, created_at REAL, updated_at REAL);
CREATE UNIQUE INDEX IF NOT EXISTS jobs_active_uniq
  ON jobs(project_id, kind, ifnull(clip_id,'')) WHERE status IN ('queued','running');
"""

CLIP_JSON = ("reasons", "words", "style")
DEFAULT_SETTINGS = {"language": "auto", "clip_seconds": 30, "max_clips": 5, "aspect": "9:16",
                    "preset": "classic_white", "blur_bg": False, "whisper_model": "base"}


class DB:
    def __init__(self, path: Path):
        self.path = str(path)
        with closing(self._c()) as c:
            c.executescript(SCHEMA)
            ccols = {r[1] for r in c.execute("PRAGMA table_info(clips)")}
            if "subtitles" not in ccols:   # 1 = subtitle ditempel saat export (default), 0 = disembunyikan
                c.execute("ALTER TABLE clips ADD COLUMN subtitles INTEGER DEFAULT 1")
            c.commit()

    def _c(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        return c

    def _q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with closing(self._c()) as c:
            return c.execute(sql, args).fetchall()

    def _x(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with closing(self._c()) as c:
            cur = c.execute(sql, args)
            c.commit()
            return cur

    # ---- users / settings
    def count_users(self) -> int:
        return self._q("SELECT COUNT(*) n FROM users")[0]["n"]

    def create_user(self, username: str, pw_hash: str) -> int:
        return self._x("INSERT INTO users(username,pw_hash,created_at) VALUES(?,?,?)",
                       (username, pw_hash, time.time())).lastrowid

    def user_by_name(self, username: str):
        r = self._q("SELECT * FROM users WHERE username=?", (username,))
        return dict(r[0]) if r else None

    def user(self, uid: int):
        r = self._q("SELECT * FROM users WHERE id=?", (uid,))
        return dict(r[0]) if r else None

    def get_settings(self, uid: int) -> dict:
        r = self._q("SELECT data FROM settings WHERE user_id=?", (uid,))
        return {**DEFAULT_SETTINGS, **(json.loads(r[0]["data"]) if r else {})}

    def set_settings(self, uid: int, data: dict) -> dict:
        merged = {**self.get_settings(uid), **data}
        self._x("INSERT INTO settings(user_id,data) VALUES(?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET data=excluded.data", (uid, json.dumps(merged)))
        return merged

    # ---- projects
    def create_project(self, uid: int, **f: Any) -> str:
        pid = uuid.uuid4().hex[:12]
        now = time.time()
        f.setdefault("options", {})
        self._x("INSERT INTO projects(id,user_id,title,source_type,source_url,video_path,language,"
                "options,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (pid, uid, f.get("title"), f.get("source_type"), f.get("source_url"),
                 f.get("video_path"), f.get("language", "auto"), json.dumps(f["options"]),
                 "queued", now, now))
        return pid

    @staticmethod
    def _project(r) -> dict:
        d = dict(r)
        d["options"] = json.loads(d.get("options") or "{}")
        return d

    def project(self, pid: str, uid: int | None = None):
        sql, args = "SELECT * FROM projects WHERE id=?", (pid,)
        if uid is not None:
            sql, args = sql + " AND user_id=?", (pid, uid)
        r = self._q(sql, args)
        return self._project(r[0]) if r else None

    def projects(self, uid: int) -> list[dict]:
        return [self._project(r) for r in
                self._q("SELECT * FROM projects WHERE user_id=? ORDER BY created_at DESC", (uid,))]

    def update_project(self, pid: str, **f: Any) -> None:
        if not f:
            return
        if "options" in f:
            f["options"] = json.dumps(f["options"])
        f["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in f)
        self._x(f"UPDATE projects SET {cols} WHERE id=?", (*f.values(), pid))

    def delete_project(self, pid: str) -> None:
        self._x("DELETE FROM jobs WHERE project_id=?", (pid,))
        self._x("DELETE FROM projects WHERE id=?", (pid,))

    def old_projects(self, older_than_ts: float) -> list[dict]:
        return [self._project(r) for r in
                self._q("SELECT * FROM projects WHERE created_at<?", (older_than_ts,))]

    # ---- clips
    @staticmethod
    def _clip(r) -> dict:
        d = dict(r)
        for k in CLIP_JSON:
            d[k] = json.loads(d[k]) if d.get(k) else ([] if k != "style" else {})
        d["blur_bg"] = bool(d["blur_bg"])
        d["normalize"] = bool(d["normalize"])
        d["subtitles"] = d.get("subtitles") is None or bool(d["subtitles"])
        return d

    def add_clip(self, project_id: str, **f: Any) -> str:
        cid = uuid.uuid4().hex[:12]
        self._x('INSERT INTO clips(id,project_id,start,"end",score,title,reasons,words,aspect,'
                "preset,blur_bg,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (cid, project_id, f["start"], f["end"], f.get("score", 0), f.get("title"),
                 json.dumps(f.get("reasons", [])), json.dumps(f.get("words", [])),
                 f.get("aspect", "9:16"), f.get("preset", "classic_white"),
                 int(f.get("blur_bg", False)), time.time()))
        return cid

    def clip(self, cid: str):
        r = self._q("SELECT * FROM clips WHERE id=?", (cid,))
        return self._clip(r[0]) if r else None

    def clips(self, project_id: str) -> list[dict]:
        return [self._clip(r) for r in
                self._q("SELECT * FROM clips WHERE project_id=? ORDER BY score DESC", (project_id,))]

    def update_clip(self, cid: str, **f: Any) -> None:
        if not f:
            return
        for k in CLIP_JSON:
            if k in f:
                f[k] = json.dumps(f[k])
        for k in ("blur_bg", "normalize", "subtitles"):
            if k in f:
                f[k] = int(bool(f[k]))
        cols = ", ".join(f'"{k}"=?' for k in f)
        self._x(f"UPDATE clips SET {cols} WHERE id=?", (*f.values(), cid))

    def delete_clips(self, project_id: str) -> None:
        self._x("DELETE FROM clips WHERE project_id=?", (project_id,))

    # ---- jobs
    def enqueue(self, project_id: str, kind: str, clip_id: str | None = None) -> tuple[int, bool]:
        """Returns (job_id, created). If an identical job is queued/running, reuse it."""
        now = time.time()
        try:
            cur = self._x("INSERT INTO jobs(project_id,kind,clip_id,created_at,updated_at) "
                          "VALUES(?,?,?,?,?)", (project_id, kind, clip_id, now, now))
            return cur.lastrowid, True
        except sqlite3.IntegrityError:
            r = self._q("SELECT id FROM jobs WHERE project_id=? AND kind=? AND ifnull(clip_id,'')=? "
                        "AND status IN ('queued','running')", (project_id, kind, clip_id or ""))
            return r[0]["id"], False

    def claim_next(self):
        with closing(self._c()) as c:
            c.execute("BEGIN IMMEDIATE")
            r = c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
            if not r:
                c.rollback()
                return None
            c.execute("UPDATE jobs SET status='running', attempts=attempts+1, updated_at=? WHERE id=?",
                      (time.time(), r["id"]))
            c.commit()
            d = dict(r)
            d["attempts"] += 1
            return d

    def job(self, jid: int):
        r = self._q("SELECT * FROM jobs WHERE id=?", (jid,))
        return dict(r[0]) if r else None

    def update_job(self, jid: int, **f: Any) -> None:
        f["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in f)
        self._x(f"UPDATE jobs SET {cols} WHERE id=?", (*f.values(), jid))

    def requeue_running(self) -> int:
        return self._x("UPDATE jobs SET status='queued' WHERE status='running'").rowcount

    def project_jobs(self, project_id: str) -> list[dict]:
        return [dict(r) for r in self._q(
            "SELECT * FROM jobs WHERE project_id=? ORDER BY id DESC LIMIT 20", (project_id,))]

    def stats(self, uid: int) -> dict:
        p = self._q("SELECT COUNT(*) n FROM projects WHERE user_id=?", (uid,))[0]["n"]
        c = self._q("SELECT COUNT(*) n FROM clips WHERE project_id IN "
                    "(SELECT id FROM projects WHERE user_id=?)", (uid,))[0]["n"]
        j = self._q("SELECT COUNT(*) n FROM jobs WHERE status IN ('queued','running') AND project_id IN "
                    "(SELECT id FROM projects WHERE user_id=?)", (uid,))[0]["n"]
        e = self._q("SELECT COUNT(*) n FROM clips WHERE export_status='done' AND project_id IN "
                    "(SELECT id FROM projects WHERE user_id=?)", (uid,))[0]["n"]
        return {"projects": p, "clips": c, "active_jobs": j, "exports": e}
