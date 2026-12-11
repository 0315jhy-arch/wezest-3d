#!/bin/sh
# 로컬 PostgreSQL(16)을 띄우고 PostgreSQL 모드 점검(bench/pg_check.py)을 돌린 뒤 내린다.
#   · 이 작업 환경에는 initdb 가 없어서 이미 만들어 둔 클러스터(.tmp/pgdata)를 쓴다.
#   · 시험용 DB 이름은 w3dtest 이고, 시작할 때 그 DB 의 표만 지운다.
set -e
PG=/workspace/.local/lib/python3.12/site-packages/pgserver/pginstall/bin
DATA=/workspace/.tmp/pgdata
PORT=5433
export PATH=$PG:$PATH
mkdir -p /workspace/.tmp/pglog

started=0
if ! pg_isready -h 127.0.0.1 -p $PORT -q 2>/dev/null; then
  $PG/pg_ctl -D $DATA -o "-p $PORT -k /tmp -c listen_addresses=127.0.0.1" \
    -l /workspace/.tmp/pglog/x.log start >/dev/null
  started=1
fi
trap 'test $started = 1 && $PG/pg_ctl -D $DATA stop -m fast >/dev/null 2>&1' EXIT
for i in $(seq 1 30); do
  pg_isready -h 127.0.0.1 -p $PORT -q && break
  sleep 0.5
done
createdb -h 127.0.0.1 -p $PORT -U postgres w3dtest 2>/dev/null || true
cd "$(dirname "$0")/.."
DATABASE_URL="postgresql://postgres@127.0.0.1:$PORT/w3dtest" python3 bench/pg_check.py
