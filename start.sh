#!/usr/bin/env bash
# Idempotent Codespaces startup: keep a healthy instance, otherwise start one.
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
LOG="/tmp/clipper.log"
PIDFILE="/tmp/clipper-uvicorn.pid"
HEALTH="http://127.0.0.1:7860/api/health"

if curl -fsS --max-time 2 "$HEALTH" >/dev/null 2>&1; then
  echo "Clipper Studio sudah aktif."
  exit 0
fi

# Remove only a stale PID file; do not pkill by a broad command-line pattern.
if [ -f "$PIDFILE" ]; then
  old_pid="$(cat "$PIDFILE" 2>/dev/null || true)"
  if [ -n "$old_pid" ] && kill -0 "$old_pid" 2>/dev/null; then
    echo "Server sedang mulai (PID $old_pid), menunggu health check..."
  else
    rm -f "$PIDFILE"
    old_pid=""
  fi
else
  old_pid=""
fi

if [ -z "$old_pid" ]; then
  nohup bash "$ROOT/run.sh" >> "$LOG" 2>&1 </dev/null &
  echo $! > "$PIDFILE"
fi

for _ in $(seq 1 45); do
  if curl -fsS --max-time 2 "$HEALTH" >/dev/null 2>&1; then
    echo "Clipper Studio siap di port 7860."
    exit 0
  fi
  sleep 1
done

echo "GAGAL: server belum merespons. Log terakhir:"
tail -50 "$LOG"
exit 1
