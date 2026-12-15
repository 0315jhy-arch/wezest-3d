#!/bin/sh
# 2026-12-15 두 번째 6건 점검 — 퀸쿡 국자·더마 의자/앞모습·피드 댓글·지우기·
# 신뢰 쌓기존 의자 방향·사업 설명 퀴즈. 스크린샷은 bench/results/ 에 남는다.
set -e
PORT=5078
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
export WEZEST3D_DB_PATH=/tmp/w3d_fixb.db
rm -f /tmp/w3d_fixb.db /tmp/w3d_fixb.db-wal /tmp/w3d_fixb.db-shm
python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 60 >/tmp/w3d_fixb_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/fixes_1215b.py "http://127.0.0.1:$PORT"
