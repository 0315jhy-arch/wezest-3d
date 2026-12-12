#!/bin/sh
# 매월 1일 시상식 집계 점검 — 지난달(2026-11) 기록 4명으로 세 부문·동점·월 경계를 본다.
cd "$(dirname "$0")/.."
mkdir -p bench/results
python3 bench/award_ceremony.py
