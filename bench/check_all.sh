#!/bin/sh
# 로컬에서 돌릴 수 있는 검사 전부 (서버 없이).
set -e
cd "$(dirname "$0")/.."
python3 bench/test_pool.py
python3 bench/awards_check.py
python3 bench/count_queries.py
