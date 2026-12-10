#!/usr/bin/env bash
# Memasang semua kebutuhan Clipper Studio. Jalankan dari mana saja:  bash .devcontainer/setup.sh
cd "$(dirname "$0")/.." || exit 1
fail() { echo; echo "GAGAL: $*"; echo "Salin pesan di atas ke Claude untuk diperbaiki."; exit 1; }
say()  { echo; echo "==> $*"; }

say "1/4  FFmpeg dan font"
if command -v ffmpeg >/dev/null 2>&1 && fc-list 2>/dev/null | grep -qi dejavu; then
  echo "sudah terpasang"
else
  sudo apt-get update -y || echo "(peringatan apt-get update diabaikan, lanjut memasang)"
  sudo apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core fontconfig \
    || fail "FFmpeg tidak bisa dipasang."
fi
ffmpeg -version | head -1

say "2/4  Paket Python (virtualenv .venv, beberapa menit)"
command -v python3 >/dev/null 2>&1 || fail "python3 tidak ditemukan."
[ -x .venv/bin/python ] || python3 -m venv .venv || fail "Gagal membuat virtualenv."
.venv/bin/python -m pip install --upgrade pip -q
.venv/bin/python -m pip install -r backend/requirements.txt || fail "pip install gagal (cek koneksi atau pesan di atas)."
.venv/bin/python -c "import fastapi, uvicorn, faster_whisper, cv2; print('paket Python OK')" \
  || fail "Paket terpasang tapi tidak bisa di-import."
[ -x .venv/bin/yt-dlp ] && echo "yt-dlp OK" || echo "PERINGATAN: yt-dlp tidak ada (impor link tidak jalan, upload tetap bisa)."

say "3/4  Frontend (beberapa menit)"
FRONT=ok
if [ -f frontend/package.json ] && command -v npm >/dev/null 2>&1; then
  if (cd frontend && npm install --no-audit --no-fund && npm run build) > /tmp/frontend-build.log 2>&1 && [ -d frontend/dist ]; then
    rm -rf backend/static && cp -r frontend/dist backend/static && echo "frontend dibangun"
  else
    FRONT=gagal
    echo "PERINGATAN: build frontend gagal. 40 baris terakhir log (/tmp/frontend-build.log):"
    tail -40 /tmp/frontend-build.log
  fi
else
  FRONT=gagal; echo "PERINGATAN: npm atau folder frontend tidak ditemukan."
fi

say "4/4  Cek aplikasi backend bisa dimuat"
(cd backend && DATA_DIR=/tmp/clipper-selfcheck ../.venv/bin/python -c "import app.main; print('app.main OK')") \
  || fail "Backend gagal dimuat (lihat error di atas)."

echo
if [ "$FRONT" = ok ]; then
  echo "SELESAI. Jalankan:  bash start.sh"
else
  echo "Backend siap, TAPI frontend gagal dibangun (lihat peringatan di atas). Tanpa frontend layar kosong."
fi
