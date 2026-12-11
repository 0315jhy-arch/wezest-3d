#!/bin/sh
# 로컬 서버를 띄우고, 두 사람(아이폰·안드로이드 화면)으로 접속자 수·이동/응원 반영
# 속도·자전거 높이를 직접 확인한 뒤 서버를 끈다.
set -e
PORT=5064
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
rm -f /tmp/w3d_rt.db /tmp/w3d_rt.db-wal /tmp/w3d_rt.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_rt.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 60 >/tmp/w3d_rt_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/realtime.py "http://127.0.0.1:$PORT"
