# Checklist pengujian

## Sudah otomatis (45 tes, `backend/tests`)
- [x] Render 9:16, 1:1, 16:9 → ukuran, codec H.264/AAC, durasi benar
- [x] Blur background, crop keyframe, karaoke, sumber tanpa audio, file rusak ditolak
- [x] Enam preset subtitle menghasilkan ASS valid; teks diedit; injeksi tag ASS dibersihkan
- [x] Deteksi klip (hook, tanpa tumpang tindih, video pendek)
- [x] Ringkasan transkrip ekstraktif (fallback kosong, pemilihan kalimat, batas panjang)
- [x] Hash password, token (scope/kedaluwarsa), validasi URL (SSRF), nama file, magic bytes
- [x] Analisis → ekspor lewat antrean job (transkripsi tiruan), dedupe, retry, pemulihan setelah restart, pembersihan file lama
- [x] Perintah yt-dlp dibangun tanpa shell

## Diuji di browser (Chromium, viewport 412x915) terhadap route backend asli + FFmpeg asli
Memakai pengganti ringan FastAPI dan transkripsi tiruan (lingkungan pembuat tanpa internet).
- [x] Buat akun, login, logout, password salah ditolak, setup kedua diblokir, akses tanpa token 401
- [x] Upload, file palsu ditolak, analisis, klip muncul, editor, ganti rasio/preset, edit subtitle, trim
- [x] Ekspor lalu unduh: MP4 H.264 + AAC dengan ukuran sesuai rasio
- [x] Impor URL ke alamat privat ditolak; riwayat dan hapus proyek; simpan pengaturan
- [x] Jalur gagal: Whisper tidak terpasang menghasilkan pesan jelas
- [x] Upload per potongan: 32 MB (8 potongan) identik byte per byte; proxy menolak body besar → potongan mengecil otomatis;
      koneksi putus sebelum dan sesudah potongan tersimpan → lanjut tanpa korup; batal di tengah → file sementara dihapus
- [x] File terlalu besar, ekstensi salah, isi bukan video, nama tanpa ekstensi (Android) → pesan jelas
- [x] 401 dari proxy tidak menghapus login; 401 dari aplikasi → layar login

## Belum pernah dijalankan (harus Anda uji di Codespaces)
- [ ] FastAPI/Starlette/Pydantic asli (validasi, Range request untuk seek video)
- [ ] Tampilan visual dengan Tailwind asli di Chrome Android (bundel uji tanpa Tailwind)
- [ ] `npm install` + `npm run build` (vite) dan `npm run typecheck`
- [ ] faster-whisper asli: akurasi Indonesia/Inggris, unduh model
- [ ] yt-dlp asli, deteksi wajah asli (cascade OpenCV)
- [ ] `bash start.sh` → "SERVER JALAN", `ffmpeg: true`
- [ ] Setup akun pemilik, logout, login, login salah 5x → ditolak sementara
- [ ] **Upload dari Chrome Android lewat tunnel Codespaces** (belum pernah diuji nyata; ini inti perbaikan v3)
- [ ] Upload MP4 pendek (1-2 menit, ada ucapan) → proses selesai, klip muncul
- [ ] Upload file `.txt` diganti nama `.mp4` → ditolak
- [ ] Transkripsi Indonesia dan Inggris akurat (model base)
- [ ] Impor URL publik (coba non-YouTube dulu) → berhasil atau pesan error jelas
- [ ] Editor: trim, ganti rasio, ganti preset, ukuran/posisi/warna, edit teks subtitle
- [ ] Ekspor 9:16, 1:1, 16:9 → unduh ke Android, putar, **tidak ada watermark**
- [ ] Highlight kata dan karaoke tampil di hasil ekspor
- [ ] Video dengan wajah: crop mengikuti wajah; tanpa wajah: crop tengah + catatan
- [ ] Tampilan di Chrome Android: tanpa scroll horizontal, tombol mudah diketuk, bottom nav
- [ ] Tanpa kunci API apa pun, semua fitur inti jalan
- [ ] Hapus proyek → file ikut terhapus
