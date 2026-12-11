#!/bin/sh
# 로컬 서버를 띄우고 AI 제품 상담소를 화면에서 실제로 써 본다(bench/ai.py).
set -e
PORT=5064
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
rm -f /tmp/w3d_ai.db /tmp/w3d_ai.db-wal /tmp/w3d_ai.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_ai.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 90 >/tmp/w3d_ai_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/ai.py "http://127.0.0.1:$PORT"
