"""Runtime settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    max_upload_mb: int
    max_video_minutes: int
    max_clips: int
    whisper_model: str
    whisper_threads: int
    secret_key: str
    token_ttl_hours: int
    retention_days: int
    worker_count: int
    max_attempts: int
    cascade_path: str

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "clipper.db"


def _load_secret(data_dir: Path) -> str:
    env = os.environ.get("SECRET_KEY", "").strip()
    if len(env) >= 32:
        return env
    f = data_dir / ".secret"
    if f.exists():
        return f.read_text().strip()
    key = secrets.token_hex(32)
    f.write_text(key)
    os.chmod(f, 0o600)
    return key


def load_settings() -> Settings:
    data_dir = Path(os.environ.get("DATA_DIR", "./data")).resolve()
    for sub in ("", "uploads", "exports", "tmp", "models"):
        (data_dir / sub).mkdir(parents=True, exist_ok=True)
    return Settings(
        data_dir=data_dir,
        max_upload_mb=_int("MAX_UPLOAD_MB", 500),
        max_video_minutes=_int("MAX_VIDEO_MINUTES", 120),
        max_clips=_int("MAX_CLIPS", 8),
        whisper_model=os.environ.get("WHISPER_MODEL", "base"),
        whisper_threads=_int("WHISPER_THREADS", 2),
        secret_key=_load_secret(data_dir),
        token_ttl_hours=_int("TOKEN_TTL_HOURS", 72),
        retention_days=_int("RETENTION_DAYS", 7),
        worker_count=max(1, _int("WORKER_COUNT", 1)),
        max_attempts=max(1, _int("MAX_ATTEMPTS", 2)),
        cascade_path=os.environ.get("FACE_CASCADE_PATH", ""),
    )
