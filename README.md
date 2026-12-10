# Clipper Studio

Web app pribadi dengan Standalone AI Finder dan Video Clipper untuk menemukan momen dari video panjang lalu memotongnya jadi klip vertikal: transkripsi lokal
(faster-whisper), deteksi momen menarik, subtitle otomatis, crop 9:16/1:1/16:9,
ekspor MP4 tanpa watermark. Kode: MIT. Tanpa API berbayar.

## AI Finder

Menu **AI Finder** menerima upload MP4/MOV/WEBM atau URL publik yang didukung yt-dlp. Batas durasi default 120 menit (dapat diturunkan dengan `MAX_VIDEO_MINUTES`); batas upload default tetap 500 MB. Finder memakai transkripsi faster-whisper lokal dan pemeringkatan heuristik dari transkrip; ringkasan yang ditampilkan bersifat ekstraktif (dipilih dari kalimat transkrip), bukan generasi LLM atau jaminan viralitas. Hasil memuat timestamp, judul, alasan pemilihan, ringkasan transkrip, tautan YouTube bertimestamp untuk sumber YouTube, dan aksi untuk membuka momen di Video Clipper.

## Menjalankan di GitHub Codespaces (termasuk dari Android)

**Setup satu kali pada Codespace baru**
1. Buat repository GitHub **Private** dan unggah isi proyek ini (bukan ZIP bersarang).
2. Buat Codespace dari repository tersebut dan tunggu proses `postCreateCommand` selesai.
3. `setup.sh` memasang dependency, membangun frontend, dan menyalinnya ke `backend/static`.
4. Codespaces menjalankan `start.sh` otomatis melalui `postStartCommand` saat environment dimulai atau di-resume.
5. Buka tab **PORTS**, cari port **7860**, lalu buka alamat Private yang tersedia.
6. Buat akun pemilik saat pertama kali diminta.

**Pemakaian berikutnya:** mulai/resume Codespace dari github.com/codespaces. Server akan dinyalakan otomatis; tidak perlu mengetik `bash start.sh`. Jika Codespace benar-benar dalam keadaan stopped, environment harus di-start terlebih dahulu. Aplikasi tidak dapat berjalan ketika cloud environment sedang mati.

Port 7860 tetap **Private**. Jangan ubah menjadi Public.

## Memperbarui source pada Codespace yang sudah ada

Setelah menaruh source terbaru ke repository:
```
git pull
bash build.sh
```
Build terbaru akan disalin ke `backend/static`. Startup berikutnya dilakukan otomatis. Untuk menerapkan perubahan backend tanpa menunggu Codespace di-resume, restart Codespace atau jalankan `bash start.sh` sekali.

## Jika upload gagal

Pesan error sekarang menyebut status HTTP dan siapa yang menolak: *"Ditolak oleh jaringan atau proxy
sebelum sampai ke aplikasi (HTTP ...)"* berarti permintaan tidak sampai ke aplikasi; pesan lain berasal
dari aplikasi. Upload dikirim per potongan (default 4 MB), otomatis mengecil jika ditolak proxy atau
koneksi lambat, mencoba ulang, dan lanjut dari posisi server. Log:
```
grep -E "upload|PUT|job" /tmp/clipper.log | tail -30
```

## Batasan free tier (jujur)

- Codespaces gratis punya kuota jam dan penyimpanan per bulan, dan tidur saat idle.
  Cek di github.com/settings/billing. Biarkan *spending limit* $0.
- CPU saja. Transkripsi video 1–2 jam dapat memakan waktu sangat lama; `tiny`/`base` paling realistis. Batas durasi default 120 menit, tetapi batas upload default 500 MB.
- Model Whisper diunduh sekali saat pertama dipakai.
- URL publik diproses dengan yt-dlp. Keberhasilan bergantung pada dukungan extractor dan kebijakan situs sumber. YouTube dan beberapa situs dapat memblokir IP cloud (403/bot detection); aplikasi tidak mencoba melewati proteksi tersebut. Cadangan: unduh video yang memang boleh digunakan ke HP lalu Upload.
- File dihapus otomatis setelah `RETENTION_DAYS` (default 7 hari). Unduh hasil ekspor segera.
- Hugging Face Docker Space sekarang berbayar, jadi tidak dipakai.

## Konfigurasi

Lihat `.env.example`. Tidak ada kunci API berbayar. Atur dengan `export NAMA=nilai`
sebelum `bash start.sh`. Data ada di `~/clipper-data`, di luar repo.

## Pemecahan masalah

| Gejala | Solusi |
|---|---|
| `setup.sh` berhenti "GAGAL: ..." | Salin pesannya; langkah yang gagal tertulis jelas. |
| `start.sh` "server tidak merespons" | Log ditampilkan otomatis; juga di `/tmp/clipper.log`. |
| Server tidak otomatis aktif | Pastikan Codespace sudah Started/Resumed dan `postStartCommand` di `.devcontainer/devcontainer.json` berjalan. |
| "belum dipasang" saat start | Jalankan `bash .devcontainer/setup.sh` dulu. |
| Layar kosong / 404 | Frontend gagal dibangun. Lihat 40 baris log di akhir `setup.sh`, atau `/tmp/frontend-build.log`. |
| Port 7860 tidak ada di tab PORTS | Jalankan `bash start.sh` lagi. |
| Transkripsi gagal / proses mati | Kemungkinan kehabisan RAM. Pakai model `tiny` di Pengaturan. |
| `Transkripsi gagal (TypeError: ... metadata_errors)` | PyAV terbaru tidak cocok dengan faster-whisper. Sudah dihindari sejak v5: audio dibaca sendiri, tidak lewat PyAV. |
| Impor link "deteksi bot" atau HTTP 403 | Situs menolak IP cloud; coba sumber publik lain atau gunakan Upload. |
| Lupa password | `rm ~/clipper-data/clipper.db*` (menghapus semua proyek), lalu buat akun baru. |

## Pengembangan & tes

```
cd backend && ../.venv/bin/python -m unittest discover -s tests -t .
```

## Lisensi

Kode: MIT (`LICENSE`). Peringatan **GPL (FFmpeg + x264)** ada di `THIRD_PARTY_LICENSES.md`.
Lisensi software tidak memberi hak atas video sumber.
