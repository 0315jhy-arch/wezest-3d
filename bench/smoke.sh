#!/bin/sh
# 로컬 서버를 띄우고 API 점검(bench/smoke.py)을 돌린 뒤 서버를 끈다.
set -e
PORT=5058
cd "$(dirname "$0")/.."
rm -f /tmp/w3d_smoke.db /tmp/w3d_smoke.db-wal /tmp/w3d_smoke.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_smoke.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 60 >/tmp/w3d_smoke_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/smoke.py "http://127.0.0.1:$PORT"
