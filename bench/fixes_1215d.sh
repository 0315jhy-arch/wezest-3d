#!/bin/sh
# 로컬 서버를 띄우고 2026-12-15 일곱 건(bench/fixes_1215d.py)을 화면에서 확인한 뒤 서버를 끈다.
set -e
PORT=5088
cd "$(dirname "$0")/.."
mkdir -p bench/results
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
rm -f /tmp/w3d_d7.db /tmp/w3d_d7.db-wal /tmp/w3d_d7.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_d7.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 180 >/tmp/w3d_d7_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 60); do curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break; sleep 0.5; done
python3 bench/fixes_1215d.py "http://127.0.0.1:$PORT"
