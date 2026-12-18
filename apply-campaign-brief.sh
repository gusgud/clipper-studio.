#!/usr/bin/env bash
# Menambahkan fitur opsional "Campaign Brief" ke AI Finder. Aman: berhenti tanpa mengubah apa pun jika kode
# tidak cocok; checkpoint git dulu; batal otomatis jika tes atau build gagal. TIDAK push, TIDAK menyentuh main.
cd "$(dirname "$0")" || exit 1
say()  { echo; echo "==> $*"; }
stop() { echo; echo "BERHENTI: $*"; exit 1; }

[ -d .git ] || stop "ini bukan folder repo git."
BR="$(git branch --show-current)"
say "Branch aktif: $BR"
case "$BR" in main|master) stop "jangan jalankan di '$BR'. Pindah ke branch ai-finder-development dulu." ;; esac
PY=python3; [ -x .venv/bin/python ] && PY="$PWD/.venv/bin/python"
GIT="git -c user.name=${GIT_AUTHOR_NAME:-clipper} -c user.email=${GIT_AUTHOR_EMAIL:-clipper@example.com}"

say "1/6 Memeriksa kecocokan kode (belum mengubah apa pun)"
$PY scripts/patch_campaign_brief.py . --check || stop "kode di branch ini berbeda dari yang diperkirakan. Tidak ada yang diubah. Kirim hasil di atas ke Claude."

say "2/6 Membuat checkpoint git"
git add -A && $GIT commit -q -m "Checkpoint sebelum Campaign Brief" 2>/dev/null && echo "checkpoint dibuat" || echo "(tidak ada perubahan baru untuk di-checkpoint)"
rollback() { echo; echo "Membatalkan perubahan (kembali ke checkpoint)..."; git reset -q --hard HEAD; }

say "3/6 Menerapkan perubahan"
$PY scripts/patch_campaign_brief.py . || stop "gagal menerapkan."
$PY -m py_compile backend/app/brief.py backend/app/detect.py backend/app/pipeline.py backend/app/main.py || { rollback; stop "ada error sintaks. Perubahan dibatalkan."; }

say "4/6 Menjalankan tes Campaign Brief (sekitar 15 detik)"
(cd backend && $PY -m unittest tests.test_brief 2>&1 | tail -6)
(cd backend && $PY -m unittest tests.test_brief >/dev/null 2>&1) || { rollback; stop "tes gagal. Perubahan dibatalkan."; }
if [ -z "${SKIP_FULL:-}" ]; then
  say "   Tes lama (regresi, hanya informasi)"
  (cd backend && $PY -m unittest discover -s tests -t . 2>&1 | tail -4)
fi

if [ -z "${SKIP_BUILD:-}" ] && [ -f build.sh ]; then
  say "5/6 Membangun frontend (beberapa menit)"
  bash build.sh || { rollback; stop "build frontend gagal. Perubahan dibatalkan; tampilan lama tetap dipakai."; }
else
  say "5/6 Build frontend dilewati"
fi

if [ -z "${SKIP_START:-}" ] && [ -f start.sh ]; then
  say "6/6 Memulai ulang server agar kode baru termuat"
  OLD="$(cat /tmp/clipper-uvicorn.pid 2>/dev/null)"
  if [ -n "$OLD" ] && ps -p "$OLD" -o args= 2>/dev/null | grep -q uvicorn; then
    kill "$OLD" 2>/dev/null; sleep 2
  fi
  rm -f /tmp/clipper-uvicorn.pid
  bash start.sh
else
  say "6/6 Restart server dilewati"
fi

git add -A && $GIT commit -q -m "Tambah Campaign Brief opsional pada AI Finder" && echo && echo "Perubahan di-commit (lokal)."
echo
echo "SELESAI. Buka AI Finder: ada kolom 'Campaign brief (opsional)'. Kosong = perilaku lama persis."
echo "Belum di-push ke GitHub. Jika sudah puas: git push"
