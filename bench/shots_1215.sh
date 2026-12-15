#!/bin/sh
# 2026-12-15 요청 5가지(약속삭제·더보기 3개 제거·10코어 피드공유·퀸쿡 냄비뚜껑·더마 의자+거울) 점검.
set -e
PORT=5076
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
mkdir -p bench/results
rm -f /tmp/w3d_shots.db /tmp/w3d_shots.db-wal /tmp/w3d_shots.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_shots.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 90 >/tmp/w3d_shots_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/shots_1215.py "http://127.0.0.1:$PORT"
