#!/bin/sh
# 가방 4종 미리보기 스크린샷(bench/results/bag_*.png).
set -e
PORT=5072
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
rm -f /tmp/w3d_bag.db /tmp/w3d_bag.db-wal /tmp/w3d_bag.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_bag.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 60 >/tmp/w3d_bag_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/ui_bags.py "http://127.0.0.1:$PORT"
