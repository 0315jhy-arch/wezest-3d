#!/bin/sh
# 로컬 서버를 띄우고 음원듣기존(오늘의 음원·목록·BGM) 점검(bench/audio_zone.py)을 돌린 뒤 서버를 끈다.
set -e
PORT=5081
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
mkdir -p bench/results
rm -f /tmp/w3d_audio.db /tmp/w3d_audio.db-wal /tmp/w3d_audio.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_audio.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 60 >/tmp/w3d_audio_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/audio_zone.py "http://127.0.0.1:$PORT"
