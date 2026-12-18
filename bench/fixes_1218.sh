#!/bin/sh
# 로컬 서버를 띄우고 2026-12-18 두 가지(것모닝 인증사진 삭제 · 퀸쿡 액자 아래 칸 확대)를
# 화면·API 에서 확인한 뒤 서버를 끈다.
set -e
PORT=5099
cd "$(dirname "$0")/.."
mkdir -p bench/results
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
DB=/tmp/w3d_1218.db
rm -f $DB $DB-wal $DB-shm
WEZEST3D_DB_PATH=$DB W3D_TEST_DB=$DB python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 300 >/tmp/w3d_1218_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 60); do curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break; sleep 0.5; done
W3D_TEST_DB=$DB python3 bench/fixes_1218.py "http://127.0.0.1:$PORT" $2
