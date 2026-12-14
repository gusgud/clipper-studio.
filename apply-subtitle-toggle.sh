#!/usr/bin/env bash
# Menambahkan toggle "Tampilkan subtitle di hasil ekspor" ke branch kerja Anda.
# Aman: berhenti tanpa mengubah apa pun jika kode tidak cocok; membuat checkpoint git dulu;
# membatalkan otomatis jika tes atau build gagal. TIDAK melakukan push dan TIDAK menyentuh main.
cd "$(dirname "$0")" || exit 1
say()  { echo; echo "==> $*"; }
stop() { echo; echo "BERHENTI: $*"; exit 1; }

[ -d .git ] || stop "ini bukan folder repo git."
BR="$(git branch --show-current)"
say "Branch aktif: $BR"
case "$BR" in main|master) stop "jangan jalankan di '$BR'. Pindah ke branch ai-finder-development dulu." ;; esac
PY=python3; [ -x .venv/bin/python ] && PY="$PWD/.venv/bin/python"

say "1/6 Memeriksa kecocokan kode (belum mengubah apa pun)"
$PY scripts/patch_subtitle_toggle.py . --check || stop "kode di branch ini berbeda dari yang diperkirakan. Tidak ada yang diubah. Kirim hasil di atas ke Claude."

say "2/6 Membuat checkpoint git"
git add -A && git -c user.name="${GIT_AUTHOR_NAME:-clipper}" -c user.email="${GIT_AUTHOR_EMAIL:-clipper@example.com}" \
  commit -q -m "Checkpoint sebelum toggle subtitle" 2>/dev/null && echo "checkpoint dibuat" || echo "(tidak ada perubahan baru untuk di-checkpoint)"
rollback() { echo; echo "Membatalkan perubahan (kembali ke checkpoint)..."; git reset -q --hard HEAD; }

say "3/6 Menerapkan perubahan"
$PY scripts/patch_subtitle_toggle.py . || stop "gagal menerapkan."
$PY -m py_compile backend/app/db.py backend/app/main.py backend/app/pipeline.py || { rollback; stop "ada error sintaks. Perubahan dibatalkan."; }

say "4/6 Menjalankan tes toggle subtitle (export sungguhan, sekitar 30-60 detik)"
(cd backend && $PY -m unittest tests.test_subtitle_toggle 2>&1 | tail -15)
(cd backend && $PY -m unittest tests.test_subtitle_toggle >/dev/null 2>&1) || { rollback; stop "tes gagal. Perubahan dibatalkan."; }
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
  say "6/6 Memulai ulang server"
  bash start.sh
else
  say "6/6 Restart server dilewati"
fi

git add -A && git -c user.name="${GIT_AUTHOR_NAME:-clipper}" -c user.email="${GIT_AUTHOR_EMAIL:-clipper@example.com}" \
  commit -q -m "Tambah toggle tampil/sembunyikan subtitle saat export" && echo && echo "Perubahan di-commit (lokal)."
echo
echo "SELESAI. Buka Editor, tab teks/opsi: ada toggle 'Tampilkan subtitle di hasil ekspor'."
echo "Belum di-push ke GitHub. Jika sudah puas: git push"
