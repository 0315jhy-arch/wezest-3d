#!/bin/sh
# 로컬 서버를 띄우고 '한마디 → 온라인 소통 도장' 동작을 화면에서 확인한다.
set -e
PORT=5065
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
rm -f /tmp/w3d_hanmadi.db /tmp/w3d_hanmadi.db-wal /tmp/w3d_hanmadi.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_hanmadi.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 90 >/tmp/w3d_hanmadi_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/hanmadi.py "http://127.0.0.1:$PORT"
