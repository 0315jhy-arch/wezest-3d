#!/bin/sh
# 이번 수정 7가지 화면 점검(아이폰 크기 헤드리스 크롬) — 안내원 이름·하루 목표·하루 리셋·
# 시상식 모달·가방·아이폰 하단. 스크린샷은 bench/results/ 에 남는다.
set -e
PORT=5071
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
rm -f /tmp/w3d_uifix.db /tmp/w3d_uifix.db-wal /tmp/w3d_uifix.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_uifix.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 60 >/tmp/w3d_uifix_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/ui_fixes.py "http://127.0.0.1:$PORT"
