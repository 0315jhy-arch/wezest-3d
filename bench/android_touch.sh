#!/bin/sh
# 로컬 서버를 띄우고, 안드로이드·아이폰 두 화면에서 '캐릭터 눌러 응원' 등
# 터치 조작을 실제 터치 이벤트로 점검한 뒤 서버를 끈다.
set -e
PORT=5063
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
rm -f /tmp/w3d_touch.db /tmp/w3d_touch.db-wal /tmp/w3d_touch.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_touch.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 60 >/tmp/w3d_touch_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/android_touch.py "http://127.0.0.1:$PORT"
