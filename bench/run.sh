#!/bin/sh
# 로컬 서버를 띄우고 → 헤드리스 크로미움 측정 → 서버 종료. (한 명령 안에서 돌려야 프로세스가 산다)
# 사용: bench/run.sh [측정라벨] [측정초] [출력json]
set -e
LABEL=${1:-run}
SECS=${2:-5}
OUT=${3:-bench/results/bench_$LABEL.json}
PORT=5057
cd "$(dirname "$0")/.."
mkdir -p bench/results
export LD_LIBRARY_PATH=/workspace/.tmpdl/prefix/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/usr/lib/x86_64-linux-gnu:/workspace/.tmp/sysroot/lib/x86_64-linux-gnu
rm -f /tmp/w3d_test.db /tmp/w3d_test.db-wal /tmp/w3d_test.db-shm
WEZEST3D_DB_PATH=/tmp/w3d_test.db python3 -m gunicorn app:app --bind 127.0.0.1:$PORT \
  --workers 1 --worker-class gthread --threads 8 --timeout 60 >/tmp/w3d_srv.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in $(seq 1 40); do
  curl -sf -m 2 http://127.0.0.1:$PORT/api/health >/dev/null && break
  sleep 0.5
done
python3 bench/measure.py --url "http://127.0.0.1:$PORT/" --label "$LABEL" --seconds "$SECS" --out "$OUT"
