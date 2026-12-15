#!/bin/sh
# 안내원 떨림 비교 측정 (bench/npc_flip.py) — index.html 을 그대로 서빙해 잰다
set -e
PORT=5094
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
rm -f /tmp/w3d_flip.db /tmp/w3d_flip.db-wal /tmp/w3d_flip.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_flip.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 300 >/tmp/w3d_flip_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 60); do curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break; sleep 0.5; done
python3 bench/npc_flip.py "http://127.0.0.1:$PORT"
