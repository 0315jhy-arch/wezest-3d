#!/bin/sh
# 로컬 서버를 띄우고 bench/shots_1215c.py 로 이번 9건 확인용 화면을 찍는다.
# 사용: sh bench/shots_1215c.sh [view1,view2,...|all]
set -e
PORT=5081
cd "$(dirname "$0")/.."
mkdir -p bench/results
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
rm -f /tmp/w3d_c.db /tmp/w3d_c.db-wal /tmp/w3d_c.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_c.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 120 >/tmp/w3d_c_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 60); do curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break; sleep 0.5; done
python3 bench/shots_1215c.py "http://127.0.0.1:$PORT" "${1:-all}"
