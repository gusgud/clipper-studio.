#!/usr/bin/env bash
# Tingkatkan akurasi Whisper Base (model tetap Base). Aman: berhenti tanpa mengubah apa pun jika kode
# tidak cocok; checkpoint git dulu; batal otomatis jika tes gagal. TIDAK push, TIDAK menyentuh main.
cd "$(dirname "$0")" || exit 1
say()  { echo; echo "==> $*"; }
stop() { echo; echo "BERHENTI: $*"; exit 1; }

[ -d .git ] || stop "ini bukan folder repo git."
BR="$(git branch --show-current)"
say "Branch aktif: $BR"
case "$BR" in main|master) stop "jangan jalankan di '$BR'. Pindah ke branch ai-finder-development dulu." ;; esac
PY=python3; [ -x .venv/bin/python ] && PY="$PWD/.venv/bin/python"
GIT="git -c user.name=${GIT_AUTHOR_NAME:-clipper} -c user.email=${GIT_AUTHOR_EMAIL:-clipper@example.com}"

say "1/5 Memeriksa kecocokan kode (belum mengubah apa pun)"
$PY scripts/patch_whisper_accuracy.py . --check || stop "kode di branch ini berbeda dari yang diperkirakan. Tidak ada yang diubah. Kirim hasil di atas ke Claude."

say "2/5 Membuat checkpoint git"
git add -A && $GIT commit -q -m "Checkpoint sebelum penyetelan Whisper" 2>/dev/null && echo "checkpoint dibuat" || echo "(tidak ada perubahan baru untuk di-checkpoint)"
rollback() { echo; echo "Membatalkan perubahan (kembali ke checkpoint)..."; git reset -q --hard HEAD; }

say "3/5 Menerapkan perubahan"
$PY scripts/patch_whisper_accuracy.py . || stop "gagal menerapkan."
$PY -m py_compile backend/app/media.py backend/app/transcribe.py || { rollback; stop "ada error sintaks. Perubahan dibatalkan."; }

say "4/5 Menjalankan tes Whisper (sekitar 10 detik)"
(cd backend && $PY -m unittest tests.test_whisper_accuracy 2>&1 | tail -6)
(cd backend && $PY -m unittest tests.test_whisper_accuracy >/dev/null 2>&1) || { rollback; stop "tes gagal. Perubahan dibatalkan."; }
if [ -z "${SKIP_FULL:-}" ]; then
  say "   Tes lama (regresi, hanya informasi)"
  (cd backend && $PY -m unittest discover -s tests -t . 2>&1 | tail -4)
fi

if [ -z "${SKIP_START:-}" ] && [ -f start.sh ]; then
  say "5/5 Memulai ulang server agar kode baru termuat"
  OLD="$(cat /tmp/clipper-uvicorn.pid 2>/dev/null)"
  if [ -n "$OLD" ] && ps -p "$OLD" -o args= 2>/dev/null | grep -q uvicorn; then
    kill "$OLD" 2>/dev/null; sleep 2
  fi
  rm -f /tmp/clipper-uvicorn.pid
  bash start.sh
else
  say "5/5 Restart server dilewati"
fi

git add -A && $GIT commit -q -m "Tingkatkan akurasi Whisper Base: filter audio, parameter, perapian hasil" && echo && echo "Perubahan di-commit (lokal)."
echo
echo "SELESAI. Model tetap Base. Untuk membandingkan dengan perilaku lama: WHISPER_TUNING=off bash start.sh (setelah menghentikan server)."
echo "Belum di-push ke GitHub. Jika sudah puas: git push"
