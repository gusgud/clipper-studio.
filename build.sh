#!/usr/bin/env bash
# Membangun frontend lalu MENYALINNYA ke backend/static (folder yang benar-benar disajikan server).
# 'npm run build' saja tidak cukup: hasilnya hanya ada di frontend/dist.
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/frontend" || exit 1
echo "Membangun frontend (beberapa menit)..."
if ! (npm install --no-audit --no-fund && npm run build) > /tmp/frontend-build.log 2>&1; then
  echo "GAGAL build. 40 baris terakhir log:"; tail -40 /tmp/frontend-build.log; exit 1
fi
rm -rf "$ROOT/backend/static" && cp -r dist "$ROOT/backend/static"
echo "SELESAI. Frontend terbaru dipasang. File yang disajikan:"
ls "$ROOT/backend/static/assets"
echo "Server tidak perlu di-restart. Muat ulang halaman di Chrome."
