"""연결 풀 통합 코드만 따로 검사한다 (로컬에 PostgreSQL 서버가 없어서).

가짜 풀로 확인하는 것:
  · db() 가 풀에서 꺼내 온 연결을 쓰는가
  · with 블록을 나가면 close() 가 연결을 '닫지 않고' 풀에 돌려주는가
  · 커밋/롤백이 그대로 일어나는가
"""
import sys

sys.path.insert(0, ".")

import app  # noqa: E402


class FakeRaw:
    closed = False

    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.queries = []

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True

    def cursor(self):
        raise AssertionError("이 검사는 커서를 쓰지 않는다")


class FakePool:
    def __init__(self):
        self.raw = FakeRaw()
        self.gets = 0
        self.puts = []

    def getconn(self):
        self.gets += 1
        return self.raw

    def putconn(self, conn):
        self.puts.append(conn)


fails = []
app.DB_KIND = "postgres"          # 이 검사는 PostgreSQL 가정
app._DATABASE_URL = "postgresql://user:pw@localhost/db"
pool = FakePool()
app._POOL = None
app._POOL_ERROR = ""
app._postgres_pool = lambda url: pool          # 풀 생성은 진짜 대신 가짜로

conn = app.db()
if not isinstance(conn, app.Conn) or conn.pooled is not pool:
    fails.append("db() 가 풀 연결을 감싸지 않았다")
with conn as c:
    c.raw.queries.append("q")
if pool.gets != 1:
    fails.append("getconn 횟수 %d" % pool.gets)
if len(pool.puts) != 1:
    fails.append("putconn 횟수 %d (close 가 풀로 돌려주지 않음)" % len(pool.puts))
if pool.raw.closed:
    fails.append("풀에 돌려줬는데 실제 연결을 닫았다")
if pool.raw.commits != 1:
    fails.append("commit %d" % pool.raw.commits)

# 예외가 나면 롤백하고 돌려준다
conn = app.db()
try:
    with conn:
        raise ValueError("일부러")
except ValueError:
    pass
if pool.raw.rollbacks != 1:
    fails.append("rollback %d" % pool.raw.rollbacks)
if len(pool.puts) != 2:
    fails.append("예외 뒤 putconn 횟수 %d" % len(pool.puts))

# 풀에서 못 꺼내면 예전 방식(직접 접속)으로 넘어가고, 그 뒤로는 풀을 쓰지 않는다
class BrokenPool:
    def getconn(self):
        raise RuntimeError("pool exhausted")

    def putconn(self, c):
        pass


app._POOL = None
app._POOL_ERROR = ""
app._postgres_pool = lambda url: BrokenPool()
called = {"n": 0}


def fake_direct(url):
    called["n"] += 1
    return app.Conn(FakeRaw(), "postgres")


app._connect_postgres = fake_direct
c3 = app.db()
if not isinstance(c3, app.Conn) or c3.pooled is not None:
    fails.append("풀 실패 시 직접 접속으로 넘어가지 않았다")
if called["n"] != 1:
    fails.append("직접 접속 횟수 %d" % called["n"])
if app._POOL is not None or not app._POOL_ERROR:
    fails.append("풀 실패가 기록되지 않았다: %r %r" % (app._POOL, app._POOL_ERROR))
app.db()
if called["n"] != 2:
    fails.append("풀 실패 뒤에도 풀을 다시 시도했다")

if fails:
    print("실패:")
    for f in fails:
        print("  - " + f)
    sys.exit(1)
print("연결 풀 통합 검사 통과")
