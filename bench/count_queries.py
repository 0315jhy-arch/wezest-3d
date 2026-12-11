"""엔드포인트마다 DB 왕복(문장)이 몇 번인지 세어 본다.

이 서버 환경에서는 Neon 왕복 한 번이 약 0.7초라, 문장 수가 곧 응답 시간이다.

※ 이 스크립트는 SQLite 모드로 잰다. 운영(PostgreSQL)에서 도장(/api/check)과
   자동 로그인(/api/session)은 **한 문장(CTE)** 으로 처리하므로 아래 숫자와 다르다.
   운영과 같은 경로는 `sh bench/pg_check.sh` 로 잰다 (둘 다 1문장·커밋 0).

실행: python3 bench/count_queries.py
"""
import os
import sys
import tempfile

sys.path.insert(0, ".")
os.environ["WEZEST3D_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "count.db")

import app  # noqa: E402

COUNT = {"n": 0, "sql": []}
_orig = app.Conn.execute


def counting_execute(self, sql, params=()):
    COUNT["n"] += 1
    COUNT["sql"].append(" ".join(sql.split())[:70])
    return _orig(self, sql, params)


app.Conn.execute = counting_execute

c = app.app.test_client()
c.post("/api/enter", json={"name": "하연", "cloth": 0x334455, "hair": 0x222222,
                           "gender": "f"})
c.post("/api/presence", json={"name": "하연", "x": 1, "z": 2, "ry": 0})
c.post("/api/check", json={"name": "하연", "item": "book", "checked": True})
c.get("/api/board")

CASES = [
    ("GET  /api/session", "get", "/api/session", None),
    ("POST /api/presence", "post", "/api/presence",
     {"name": "하연", "x": 1.2, "z": 2.2, "ry": 0.1}),
    ("GET  /api/board (캐시)", "get", "/api/board", None),
    ("POST /api/check (도장)", "post", "/api/check",
     {"name": "하연", "item": "audio", "checked": True}),
    ("GET  /api/feed", "get", "/api/feed", None),
    ("GET  /api/wishes", "get", "/api/wishes", None),
    ("GET  /api/rankings", "get", "/api/rankings", None),
    ("GET  /api/awards", "get", "/api/awards", None),
    ("GET  /api/zones", "get", "/api/zones", None),
    ("POST /api/cheer_msg", "post", "/api/cheer_msg",
     {"name": "하연", "to": "하연둘"}),
]

# 한 번 미리 돌려 표 만들기(push 표 등 최초 1회 작업)를 끝내고 잰다
for label, method, path, payload in CASES:
    getattr(c, method)(path, json=payload) if payload else getattr(c, method)(path)

print("%-26s %s" % ("endpoint", "DB 문장 수"))
for label, method, path, payload in CASES:
    COUNT["n"] = 0
    COUNT["sql"] = []
    getattr(c, method)(path, json=payload) if payload else getattr(c, method)(path)
    print("%-26s %2d  %s" % (label, COUNT["n"],
                             " | ".join(COUNT["sql"][:6])))
