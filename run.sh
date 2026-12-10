#!/usr/bin/env bash
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/backend" || exit 1

PY="$ROOT/.venv/bin/python"

if [ ! -x "$PY" ]; then
  echo "GAGAL: Python belum dipasang. Jalankan bash .devcontainer/setup.sh"
  exit 1
fi

export PATH="$ROOT/.venv/bin:$PATH"
export DATA_DIR="${DATA_DIR:-$HOME/clipper-data}"
export MAX_VIDEO_MINUTES="${MAX_VIDEO_MINUTES:-120}"

command -v ffmpeg >/dev/null 2>&1 || echo "PERINGATAN: ffmpeg tidak ditemukan."
[ -d static ] || echo "PERINGATAN: frontend belum dibangun, hanya API yang aktif."

exec "$PY" -m uvicorn app.main:app --host 0.0.0.0 --port 7860 --workers 1
