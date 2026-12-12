#!/bin/sh
# AI 제품 상담소 품질 점검 — 엉뚱한 제품이 나오지 않는지 서른 가지 질문.
set -e
PORT=5070
cd "$(dirname "$0")/.."
rm -f /tmp/w3d_askq.db /tmp/w3d_askq.db-wal /tmp/w3d_askq.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_askq.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 90 >/tmp/w3d_askq_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/ask_quality.py "http://127.0.0.1:$PORT"
