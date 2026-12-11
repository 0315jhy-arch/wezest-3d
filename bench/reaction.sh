#!/bin/sh
# 로컬 서버를 띄우고 반응 속도 점검(bench/reaction.py)을 돌린 뒤 서버를 끈다.
set -e
PORT=5059
cd "$(dirname "$0")/.."
rm -f /tmp/w3d_react.db /tmp/w3d_react.db-wal /tmp/w3d_react.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_react.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 60 >/tmp/w3d_react_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/reaction.py "http://127.0.0.1:$PORT"
