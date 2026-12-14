#!/usr/bin/env python3
"""Menambahkan toggle 'Tampilkan subtitle di hasil ekspor' ke Clipper Studio.

Cara kerja aman: semua titik ubah diperiksa DULU. Jika ada yang tidak cocok dengan kode di repo,
tidak ada satu file pun yang diubah. Aman dijalankan ulang (bagian yang sudah ada dilewati).

Pemakaian: python3 scripts/patch_subtitle_toggle.py <folder-repo> [--check]
"""
import os
import re
import sys

MIGRATION = (
    '{i}ccols = {{r[1] for r in c.execute("PRAGMA table_info(clips)")}}\n'
    '{i}if "subtitles" not in ccols:   # 1 = subtitle ditempel saat export (default), 0 = disembunyikan\n'
    '{i}    c.execute("ALTER TABLE clips ADD COLUMN subtitles INTEGER DEFAULT 1")\n'
)


def _db_migration(m):
    return m.group(0) + MIGRATION.format(i=m.group(1))


def _after(extra):
    """Salin baris yang cocok lalu tambahkan baris baru dengan indentasi yang sama."""
    return lambda m: m.group(0) + extra.format(i=m.group(1))


def _clone_toggle(m):
    clone = m.group(0)
    clone = clone.replace("checked={clip.normalize}", "checked={clip.subtitles !== false}")
    clone = clone.replace("patch({ normalize: e.target.checked })", "patch({ subtitles: e.target.checked })")
    clone = re.sub(r"<span>[^<]*</span>", "<span>Tampilkan subtitle di hasil ekspor</span>", clone, count=1)
    return clone + m.group(0)


# (file, deskripsi, wajib, regex, fungsi-ganti, penanda-sudah-terpasang)
EDITS = [
    ("backend/app/db.py", "migrasi kolom clips.subtitles (aman untuk database lama)", True,
     r"^([ \t]*)c\.executescript\(SCHEMA\)\n", _db_migration, "ADD COLUMN subtitles"),
    ("backend/app/db.py", "baca subtitles sebagai boolean", True,
     r'^([ \t]*)d\["normalize"\] = bool\(d\["normalize"\]\)\n',
     _after('{i}d["subtitles"] = d.get("subtitles") is None or bool(d["subtitles"])\n'), 'd["subtitles"]'),
    ("backend/app/db.py", "simpan subtitles sebagai 0/1", True,
     r'for k in \("blur_bg", "normalize"\):', lambda m: 'for k in ("blur_bg", "normalize", "subtitles"):',
     '"normalize", "subtitles"'),
    ("backend/app/main.py", "field subtitles pada ClipPatch", True,
     r"^([ \t]*)normalize: bool \| None = None\n", _after("{i}subtitles: bool | None = None\n"),
     "subtitles: bool | None"),
    ("backend/app/main.py", "patch_clip menyimpan subtitles", True,
     r'^([ \t]*)if body\.normalize is not None:\n[ \t]*f\["normalize"\] = body\.normalize\n',
     _after('{i}if body.subtitles is not None:\n{i}    f["subtitles"] = body.subtitles\n'),
     "body.subtitles"),
    ("backend/app/pipeline.py", "export melewati subtitle jika dimatikan", True,
     r"^([ \t]*)if words:\n([ \t]*ass_path = cfg\.tmp_dir / f\"\{clip\['id'\]\}\.ass\")",
     lambda m: f'{m.group(1)}if words and clip.get("subtitles", True):\n{m.group(2)}',
     'clip.get("subtitles", True)'),
    ("frontend/src/pages/Editor.tsx", "tombol toggle di Editor (meniru gaya toggle 'Normalisasi volume audio')", True,
     r"^[ \t]*<label[^>]*>(?:(?!</label>).)*?checked=\{clip\.normalize\}(?:(?!</label>).)*?"
     r"patch\(\{ normalize: e\.target\.checked \}\)(?:(?!</label>).)*?</label>[ \t]*\n",
     _clone_toggle, "patch({ subtitles: e.target.checked })"),
    ("frontend/src/pages/Editor.tsx", "pratinjau menyembunyikan subtitle saat dimatikan", False,
     r"\{line && <div style=\{capStyle\}>",
     lambda m: "{line && clip.subtitles !== false && <div style={capStyle}>",
     "clip.subtitles !== false && <div style={capStyle}>"),
]


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    check_only = "--check" in sys.argv
    texts, plan, problems = {}, [], 0
    for rel, desc, required, pattern, repl, marker in EDITS:
        path = os.path.join(root, rel)
        if not os.path.exists(path):
            print(f"  [TIDAK ADA] {rel} - {desc}")
            problems += required
            continue
        if rel not in texts:
            with open(path, encoding="utf-8", newline="") as f:
                texts[rel] = f.read()
        text = texts[rel]
        if marker in text:
            print(f"  [sudah ada] {rel} - {desc}")
            continue
        found = list(re.finditer(pattern, text, flags=re.M | re.S))
        if len(found) != 1:
            kind = "TIDAK COCOK" if not found else f"AMBIGU ({len(found)} lokasi)"
            print(f"  [{kind}{'' if required else ', opsional'}] {rel} - {desc}")
            problems += required
            continue
        m = found[0]
        texts[rel] = text[:m.start()] + repl(m) + text[m.end():]
        plan.append(rel)
        print(f"  [siap ubah] {rel} - {desc}")
    if problems:
        print(f"\nDIBATALKAN: {problems} titik ubah wajib tidak cocok. Tidak ada file yang diubah.")
        sys.exit(2)
    if check_only:
        print("\nPemeriksaan OK: semua titik ubah wajib cocok (belum ada yang ditulis).")
        return
    for rel in sorted(set(plan)):
        path = os.path.join(root, rel)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(texts[rel])
        os.replace(tmp, path)
    print(f"\nSELESAI: {len(plan)} perubahan diterapkan pada {len(set(plan))} file." if plan else "\nTidak ada yang perlu diubah.")


if __name__ == "__main__":
    main()
