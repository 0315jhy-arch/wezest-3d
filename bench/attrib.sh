#!/bin/sh
# 로컬 서버를 띄우고 프레임 비용 분석(bench/attrib.py)을 돌린 뒤 서버를 끈다.
set -e
PORT=5059
cd "$(dirname "$0")/.."
mkdir -p bench/results
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
rm -f /tmp/w3d_attrib.db /tmp/w3d_attrib.db-wal /tmp/w3d_attrib.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_attrib.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 60 >/tmp/w3d_attrib_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/attrib.py "http://127.0.0.1:$PORT" 6 bench/results/attrib.json
