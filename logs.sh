#!/usr/bin/env bash
# Menampilkan ringkasan log yang berguna untuk mendiagnosis error. Salin/screenshot hasilnya.
LOG=/tmp/clipper.log
[ -f "$LOG" ] || { echo "Belum ada log. Jalankan: bash start.sh"; exit 1; }
echo "=== Aktivitas job/upload terakhir ==="
grep -E "clipper(\.jobs|\.transcribe)? |upload" "$LOG" | tail -20
echo
echo "=== Error (traceback) terakhir ==="
python3 - "$LOG" <<'PY'
import sys
t = open(sys.argv[1], errors="replace").read()
i = t.rfind("Traceback (most recent call last)")
if i < 0:
    print("(tidak ada traceback di log)")
else:
    block = t[max(0, t.rfind("\n", 0, i - 200)):].splitlines()
    print("\n".join(block[:70]))
PY
echo
echo "=== Versi pustaka penting ==="
curl -s -m 3 localhost:7860/api/health | python3 -c "import sys,json; d=json.load(sys.stdin); print(json.dumps(d.get('versions'),indent=1))" 2>/dev/null || echo "(server tidak merespons)"
