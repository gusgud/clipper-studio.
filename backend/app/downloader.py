"""Public URL import through yt-dlp. Respects source-site access controls."""
from __future__ import annotations

import selectors
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

from .security import validate_url


class DownloadError(RuntimeError):
    pass


def build_command(url: str, out_dir: Path, max_mb: int, max_minutes: int) -> list[str]:
    """Build a conservative yt-dlp command for public, permitted media URLs."""
    return [
        "yt-dlp", "--no-playlist", "--no-warnings", "--newline",
        "--restrict-filenames", "--no-exec", "--ignore-config",
        "--socket-timeout", "20", "--retries", "3", "--fragment-retries", "3",
        "--extractor-retries", "2", "--file-access-retries", "2",
        "--retry-sleep", "http:2", "--retry-sleep", "fragment:2",
        "-f", "bv*[height<=1080]+ba/b[height<=1080]/b",
        "--merge-output-format", "mp4", "--max-filesize", f"{max_mb}M",
        "--match-filter", f"duration<=?{max_minutes * 60}",
        "--progress-template", "download:PROGRESS:%(progress.downloaded_bytes)s/%(progress.total_bytes)s",
        "-o", str(out_dir / "source.%(ext)s"), "--", url,
    ]


def _friendly(stderr: str) -> str:
    low = stderr.lower()
    if "sign in to confirm" in low or "not a bot" in low or "confirm you're not a bot" in low:
        return ("Situs sumber menolak permintaan dari server cloud (deteksi bot). "
                "Ini sering terjadi pada YouTube. Coba URL publik lain atau unduh video yang memang boleh Anda gunakan ke HP lalu upload sebagai file.")
    if "private video" in low or "members-only" in low or "private content" in low:
        return "Video privat atau khusus member. Gunakan sumber yang dapat Anda akses dan memiliki izin untuk diproses."
    if "unsupported url" in low or "no suitable extractor" in low:
        return "Format URL atau platform ini belum didukung oleh yt-dlp. Coba URL halaman video publik atau upload file dari HP."
    if "does not pass filter" in low or "max-filesize" in low or "larger than" in low:
        return "Video melebihi batas durasi atau ukuran yang diizinkan."
    if "http error 403" in low or "403: forbidden" in low:
        return "Situs sumber menolak akses (HTTP 403). Server tidak dapat mengambil video dari sumber ini."
    if "http error 429" in low or "too many requests" in low:
        return "Situs sumber membatasi permintaan sementara (HTTP 429). Coba lagi nanti."
    if "unable to download webpage" in low or "timed out" in low or "temporary failure in name resolution" in low:
        return "Koneksi ke situs sumber gagal atau timeout. Periksa URL dan coba lagi nanti."
    if "unsupported codec" in low:
        return "Format media dari sumber tidak dapat diproses. Coba upload MP4, MOV, atau WEBM."
    last = (stderr.strip().splitlines() or ["tidak diketahui"])[-1]
    return "Gagal mengunduh video: " + last[:200]


def download(url: str, out_dir: Path, *, max_mb: int, max_minutes: int,
             on_progress: Callable[[float], None] | None = None, timeout: int = 1800) -> Path:
    url = validate_url(url)
    exe = shutil.which("yt-dlp")
    if not exe:
        raise DownloadError("yt-dlp tidak terpasang di server. Jalankan setup dependency.")
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = build_command(url, out_dir, max_mb, max_minutes)
    # Replace executable lookup with the resolved executable to avoid PATH surprises.
    cmd[0] = exe
    began = time.monotonic()
    with tempfile.TemporaryFile(mode="w+t") as errf:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errf, text=True, bufsize=1)
        try:
            assert proc.stdout is not None
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ)
                while proc.poll() is None:
                    remaining = timeout - (time.monotonic() - began)
                    if remaining <= 0:
                        raise DownloadError("Unduhan melebihi batas waktu. Coba URL lain atau upload file dari HP.")
                    events = selector.select(timeout=min(1.0, remaining))
                    for key, _ in events:
                        line = key.fileobj.readline()
                        if not line:
                            continue
                        if line.startswith("PROGRESS:") and on_progress:
                            try:
                                done, total = line.split(":", 1)[1].strip().split("/", 1)
                                if int(total) > 0:
                                    on_progress(min(max(int(done) / int(total), 0.0), 1.0))
                            except (ValueError, ZeroDivisionError):
                                pass
                proc.wait(timeout=5)
        except DownloadError:
            proc.kill()
            proc.wait()
            raise
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if proc.stdout:
                proc.stdout.close()
        errf.seek(0)
        err = errf.read()
    files = sorted(f for f in out_dir.glob("source.*") if f.is_file() and f.suffix not in (".part", ".ytdl"))
    if proc.returncode != 0 or not files:
        raise DownloadError(_friendly(err))
    return files[0]
