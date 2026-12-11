"""PostgreSQL 모드 검증 — 도장 한 문장(/api/check)·자동 로그인 한 문장(/api/session).

로컬에 띄운 PostgreSQL(포트 5433)에 시험용 DB 를 만들고 앱을 PostgreSQL 모드로
불러와서, 운영과 같은 경로(autocommit 한 문장)가 실제로 도는지 본다.

확인하는 것
  · DB 왕복(문장) 수: /api/session 1, /api/check 1, 커밋 왕복 0
  · 도장 넣기/빼기/두 번 누르기/연타에서 코인·도장 정합성
  · dry(되돌리는 점검)가 DB 를 바꾸지 않는지
  · 동시에 8개 요청이 같은 도장을 눌러도 코인이 두 번 지급되지 않는지
  · 빠른 길이 실패하면 예전 방식으로 넘어가는지

실행: sh bench/pg_check.sh  (PostgreSQL 을 띄우고 끝나면 내린다)
"""
import os
import sys
import threading
import traceback

PGURL = os.environ.get("PGURL", "postgresql://postgres@127.0.0.1:5433/w3dtest")
os.environ["DATABASE_URL"] = PGURL
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psycopg                                                       # noqa: E402

# ---- 시험용 DB 비우기 (이 DB 안에서만)
keep = {"w3d_profiles", "w3d_checks", "w3d_coin_log", "w3d_presence",
        "w3d_board_events", "w3d_awards", "w3d_app_meta"}
raw = psycopg.connect(PGURL)
raw.autocommit = True
cur = raw.cursor()
cur.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")
for (t,) in cur.fetchall():
    cur.execute('DROP TABLE IF EXISTS "%s" CASCADE' % t)
cur.close()
raw.close()

import app as webapp                                                  # noqa: E402

FAIL = []
CHECKED = [0]


def expect(label, cond, extra=""):
    CHECKED[0] += 1
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


print("DB:", webapp.DB_KIND, "· pool:", "on" if webapp._POOL is not None else webapp._POOL_ERROR)
expect("PostgreSQL 모드로 떴다", webapp.DB_KIND == "postgres", webapp._DB_ERROR)

# --------------------------------------------------------- 문장·커밋 세기
COUNT = {"sql": 0, "commit": 0, "errors": []}
_lock = threading.Lock()
_exec, _named, _rb, _commit = (webapp.Conn.execute, webapp.Conn.one_named,
                               webapp.Conn.one_named_rollback, webapp.Conn.commit)


def count_exec(self, sql, params=()):
    with _lock:
        COUNT["sql"] += 1
    return _exec(self, sql, params)


def count_named(self, sql, params):
    with _lock:
        COUNT["sql"] += 1
    return _named(self, sql, params)


def count_rb(self, sql, params):
    with _lock:
        COUNT["sql"] += 1
    return _rb(self, sql, params)


def count_commit(self):
    if not self._committed:
        with _lock:
            COUNT["commit"] += 1
    return _commit(self)


webapp.Conn.execute = count_exec
webapp.Conn.one_named = count_named
webapp.Conn.one_named_rollback = count_rb
webapp.Conn.commit = count_commit

NAME = "pg점검이"
c = webapp.app.test_client()


def reset():
    COUNT["sql"] = 0
    COUNT["commit"] = 0


def measure(label, fn):
    reset()
    out = fn()
    sql, commit = COUNT["sql"], COUNT["commit"]
    print("    %-22s 문장 %d · 커밋 %d" % (label, sql, commit))
    return out, sql, commit


print("\n== 1) 입장 · 자동 로그인")
r, sql, _ = measure("POST /api/enter", lambda: c.post("/api/enter", json={
    "name": NAME, "cloth": 0x334455, "hair": 0x222222, "gender": "f"}))
d = r.get_json()
expect("enter ok", d.get("ok") is True, d)
expect("enter 가 전광판을 함께 준다", isinstance(d.get("board"), dict), list(d))
token = d.get("token")
expect("enter 토큰", bool(token))

r, sql, commit = measure("GET /api/session",
                         lambda: c.get("/api/session?token=" + token))
s = r.get_json()
expect("session found", s.get("found") is True and s.get("name") == NAME, s)
expect("session 이 프로필·오늘 도장을 준다",
       bool(s.get("profile")) and "items" in (s.get("today") or {}), list(s))
expect("session 왕복 1문장", sql == 1, sql)
expect("session 커밋 왕복 0", commit == 0, commit)
expect("session 전광판은 캐시가 있으면 함께", isinstance(s.get("board"), dict),
       list(s))

print("\n== 2) 도장 — 한 문장으로")
board = c.get("/api/board").get_json()["board"]
row = [x for x in board["today_status"] if x["name"] == NAME][0]
base_coins = c.get("/api/session?token=" + token).get_json()["profile"]["coins"]

r, sql, commit = measure("POST /api/check (넣기)", lambda: c.post(
    "/api/check", json={"name": NAME, "item": "book", "checked": True}))
d = r.get_json()
expect("check 넣기 ok·fast", d.get("ok") is True and d.get("fast") is True, d)
expect("check 왕복 1문장", sql == 1, sql)
expect("check 커밋 왕복 0", commit == 0, commit)
expect("도장이 들어감", "book" in (d.get("items") or []), d)
expect("코인 +1", d.get("coins") == base_coins + 1 and d.get("earned") == 1, d)
board = c.get("/api/board").get_json()["board"]
row = [x for x in board["today_status"] if x["name"] == NAME][0]
expect("전광판에 바로 반영", "book" in row["item_ids"], row)
events = board["events"]
expect("전광판 알림 문구", any(NAME + "님이 책 읽기를 완료하였어요 (1/10)" == e for e in events),
       events[:3])

r = c.post("/api/check", json={"name": NAME, "item": "book", "checked": True})
d = r.get_json()
expect("같은 도장 두 번 → 코인 그대로", d.get("coins") == base_coins + 1
       and d.get("earned") == 0 and d.get("added") is False, d)

r, sql, _ = measure("POST /api/check (빼기)", lambda: c.post(
    "/api/check", json={"name": NAME, "item": "book", "checked": False}))
d = r.get_json()
expect("도장이 빠짐", "book" not in (d.get("items") or []), d)
expect("코인 −1", d.get("coins") == base_coins and d.get("earned") == -1, d)

r = c.post("/api/check", json={"name": NAME, "item": "book", "checked": False})
d = r.get_json()
expect("이미 빠진 도장 또 빼기 → 코인 0 밑으로 안 내려감",
       d.get("coins") == base_coins and d.get("earned") == 0, d)

print("\n== 3) 연타 (넣기·빼기 번갈아 6번 → 짝수라 처음 상태)")
for i in range(6):
    c.post("/api/check", json={"name": NAME, "item": "audio",
                               "checked": (i % 2 == 1)})
raw = psycopg.connect(PGURL)
cur = raw.cursor()
cur.execute("SELECT COUNT(*) FROM w3d_checks WHERE name=%s AND day=%s AND item=%s",
            (NAME, webapp.today_str(), "audio"))
n_check = cur.fetchone()[0]
cur.execute("SELECT COUNT(*) FROM w3d_coin_log WHERE name=%s AND day=%s AND reason=%s",
            (NAME, webapp.today_str(), "check:audio"))
n_log = cur.fetchone()[0]
cur.execute("SELECT coins FROM w3d_profiles WHERE name=%s", (NAME,))
coins = cur.fetchone()[0]
cur.close()
raw.close()
s = c.get("/api/session?token=" + token).get_json()
expect("연타 뒤 화면·서버 같은 상태",
       ("audio" in s["today"]["items"]) == bool(n_check),
       {"items": s["today"]["items"], "n_check": n_check})
expect("연타 뒤 코인 = 도장 수만큼", coins == base_coins + n_check,
       {"coins": coins, "n_check": n_check, "base": base_coins})
expect("연타 뒤 코인 기록도 도장과 한 쌍", n_log == n_check, {"log": n_log, "check": n_check})

print("\n== 4) dry — 실행해 보고 되돌리기")
before = c.get("/api/session?token=" + token).get_json()
r, sql, _ = measure("POST /api/check dry (넣기)", lambda: c.post(
    "/api/check", json={"name": NAME, "item": "ride", "checked": True, "dry": True}))
d = r.get_json()
expect("dry 넣기: 결과는 넣은 것처럼", "ride" in (d.get("items") or []), d)
expect("dry 넣기: fast", d.get("fast") is True and d.get("dry") is True, d)
r = c.post("/api/check", json={"name": NAME, "item": "ride",
                               "checked": False, "dry": True})
d = r.get_json()
expect("dry 빼기: 결과는 뺀 것처럼", "ride" not in (d.get("items") or []), d)
after = c.get("/api/session?token=" + token).get_json()
expect("dry 뒤 도장 그대로", before["today"]["items"] == after["today"]["items"],
       {"before": before["today"]["items"], "after": after["today"]["items"]})
expect("dry 뒤 코인 그대로", before["profile"]["coins"] == after["profile"]["coins"],
       {"before": before["profile"]["coins"], "after": after["profile"]["coins"]})
board = c.get("/api/board").get_json()["board"]
row = [x for x in board["today_status"] if x["name"] == NAME][0]
expect("dry 뒤 전광판 그대로", "ride" not in row["item_ids"], row)

print("\n== 5) 동시에 8개 요청이 같은 도장을 누를 때")
start = threading.Barrier(8)
out = []


def hammer(i):
    cl = webapp.app.test_client()
    want = True if i % 2 == 0 else False
    start.wait()
    try:
        res = cl.post("/api/check", json={"name": "동시에", "item": "meeting",
                                         "checked": want})
        out.append((res.status_code, res.get_json()))
    except Exception:
        out.append((0, traceback.format_exc()[-200:]))


cl0 = webapp.app.test_client()
cl0.post("/api/enter", json={"name": "동시에", "cloth": 0x112233, "hair": 0x445566,
                             "gender": "m"})
ths = [threading.Thread(target=hammer, args=(i,)) for i in range(8)]
[t.start() for t in ths]
[t.join() for t in ths]
codes = [o[0] for o in out]
expect("8개 요청 모두 200", all(x == 200 for x in codes), codes)
s = cl0.get("/api/session").get_json()
raw = psycopg.connect(PGURL)
cur = raw.cursor()
cur.execute("SELECT COUNT(*) FROM w3d_checks WHERE name=%s AND day=%s AND item=%s",
            ("동시에", webapp.today_str(), "meeting"))
n_checks = cur.fetchone()[0]
cur.execute("SELECT COUNT(*) FROM w3d_coin_log WHERE name=%s AND day=%s AND reason=%s",
            ("동시에", webapp.today_str(), "check:meeting"))
n_log = cur.fetchone()[0]
cur.execute("SELECT coins FROM w3d_profiles WHERE name=%s", ("동시에",))
coins = cur.fetchone()[0]
cur.close()
raw.close()
expect("도장 행은 0 또는 1개", n_checks in (0, 1), n_checks)
expect("코인 기록도 0 또는 1개", n_log in (0, 1), n_log)
expect("코인 잔액 = 지급 기록 수", coins == n_log, {"coins": coins, "log": n_log})

print("\n== 6) 프로필이 없으면 예전 방식으로 (도장 유실 없이)")
r = c.post("/api/check", json={"name": "새사람", "item": "book", "checked": True})
d = r.get_json()
expect("첫 도장도 정상 처리", d.get("ok") is True and "book" in (d.get("items") or []), d)
expect("새 프로필 코인 +1", d.get("coins") == 1, d)

print("\n== 7) 빠른 길이 깨졌을 때 — 예전 방식으로 넘어가는지")
webapp._FAST_CHECK = True
_orig_sql = webapp._CHECK_ONCE_SQL
webapp._CHECK_ONCE_SQL = "SELECT 이건없는문장 FROM 없는표"
r = c.post("/api/check", json={"name": NAME, "item": "trust", "checked": True})
d = r.get_json()
webapp._CHECK_ONCE_SQL = _orig_sql
expect("깨져도 도장은 처리됨", d.get("ok") is True and "trust" in (d.get("items") or []), d)
expect("이후 이 프로세스는 예전 방식", webapp._FAST_CHECK is False, webapp._FAST_CHECK)
# 응답만 맞고 DB 에는 안 들어갔다면(커밋이 건너뛰여 롤백) 큰 문제다 → 표를 직접 본다
raw = psycopg.connect(PGURL)
cur = raw.cursor()
cur.execute("SELECT COUNT(*) FROM w3d_checks WHERE name=%s AND day=%s AND item=%s",
            (NAME, webapp.today_str(), "trust"))
fallback_saved = cur.fetchone()[0]
cur.close()
raw.close()
expect("예전 방식으로 쓴 도장이 DB 에도 남음", fallback_saved == 1, fallback_saved)
webapp._FAST_CHECK = True
c.post("/api/check", json={"name": NAME, "item": "trust", "checked": False})

print("\n== 8) 다른 기능이 그대로 도는지 (autocommit 원복 확인)")
for path in ("/api/feed", "/api/rankings", "/api/zones", "/api/awards", "/api/wishes"):
    r = c.get(path)
    expect(path + " ok", r.status_code == 200 and r.get_json().get("ok") is True,
           r.status_code)
r = c.post("/api/feed", json={"name": NAME, "text": "pg 점검 피드", "kind": "feed"})
expect("피드 쓰기 ok", r.get_json().get("ok") is True, r.get_json())

print("\n== 9) 존 읽기 — 두 번째는 DB 왕복 0번(캐시), 쓰기 뒤에는 즉시 새 값")


def read_count(path):
    reset()
    r = c.get(path)
    return r, COUNT["sql"]


c.post("/api/soop", json={"name": NAME, "mode": "online"})
c.post("/api/review", json={"name": NAME, "text": "존 점검 후기"})
c.post("/api/wishes", json={"name": NAME, "text": "존 점검 소원"})
c.post("/api/zone_session", json={"name": NAME, "zone": "audio",
                                    "time": "지금", "title": "존 점검 약속"})
webapp._CACHE.clear()

READS = [
    ("/api/soop", 1, "참석 표시"),
    ("/api/reviews", 1, "후기"),
    ("/api/wishes", 2, "소원+기도"),
    ("/api/album", 1, "사진첩"),
    ("/api/zones?zone=audio", 4, "약속+참여자+사진+개수"),
    ("/api/zones?zone=all", 2, "약속 전체+참여자"),
    ("/api/rankings", 3, "순위"),
    ("/api/awards", 3, "명예의 단상"),
    ("/api/feed", 2, "피드"),
    ("/api/shop?name=" + NAME, 1, "옷장"),
]
for path, want, label in READS:
    r, n = read_count(path)
    print("    %-26s 첫 읽기 %d문장 (%s)" % (path, n, label))
    expect(path + " 읽기 동작", r.get_json().get("ok") is True, r.status_code)
    expect(path + " 첫 읽기 문장 %d 이하" % want, n <= want, n)
    r2, n2 = read_count(path)
    expect(path + " 두 번째는 DB 왕복 0", n2 == 0, n2)

expect("SOOP 첫 읽기에 오늘 참석이 보인다",
       any(x["name"] == NAME for x in c.get("/api/soop").get_json()["attendance"]))
expect("소원 첫 읽기에 내 소원이 보인다",
       any(x["text"] == "존 점검 소원"
           for x in c.get("/api/wishes").get_json()["wishes"]))
expect("약속 첫 읽기에 내 약속이 보인다",
       any(x["title"] == "존 점검 약속"
           for x in c.get("/api/zones?zone=all").get_json()["sessions"]))
expect("피드 첫 읽기에 내 글이 보인다",
       any(x["text"] == "pg 점검 피드"
           for x in c.get("/api/feed").get_json()["posts"]))

print("  · 쓰기 뒤 캐시 무효화")
c.get("/api/soop")
c.post("/api/soop", json={"name": NAME, "mode": "offline"})
r, n = read_count("/api/soop")
expect("참석 표시를 바꾸면 다시 읽는다", n == 1, n)
expect("바뀐 참석 모드가 바로 보인다",
       any(x["name"] == NAME and x["mode"] == "offline"
           for x in r.get_json()["attendance"]), r.get_json())

c.get("/api/feed")
c.post("/api/feed", json={"name": NAME, "text": "pg 점검 피드 둘"})
r, n = read_count("/api/feed")
expect("피드를 쓰면 다시 읽는다", n == 2, n)
expect("새 글이 바로 보인다",
       any(x["text"] == "pg 점검 피드 둘" for x in r.get_json()["posts"]), None)

c.get("/api/wishes")
c.post("/api/wish_pray", json={"name": "기도이", "id":
       c.get("/api/wishes").get_json()["wishes"][0]["id"]})
r, n = read_count("/api/wishes")
expect("기도하면 소원 목록을 다시 읽는다", n == 2, n)
expect("기도 수가 바로 반영", (r.get_json()["wishes"][0]["pray_count"] or 0) >= 1,
       r.get_json()["wishes"][0])

c.get("/api/zones?zone=audio")
c.post("/api/zone_join", json={"name": NAME, "id":
       c.get("/api/zones?zone=all").get_json()["sessions"][0]["id"]})
r, n = read_count("/api/zones?zone=audio")
expect("같이하기를 하면 존 목록을 다시 읽는다", n == 4, n)

c.get("/api/shop?name=" + NAME)
c.post("/api/check", json={"name": NAME, "item": "book", "checked": True})
r, n = read_count("/api/shop?name=" + NAME)
expect("도장(코인)이 바뀌면 옷장을 다시 읽는다", n == 1, n)
expect("바뀐 코인이 옷장에 바로 보인다",
       r.get_json()["coins"] == c.get("/api/session?token=" + token)
       .get_json()["profile"]["coins"], r.get_json()["coins"])

print("\n== 10) 캐시가 사진 큰 목록을 메모리에 쌓지 않는지")
big = "data:image/png;base64," + "A" * 400000
webapp._CACHE.clear()
for i in range(4):                    # 4×약 400KB = 1.6MB (보관 상한 1.5MB 넘김)
    rr = c.post("/api/album", json={"name": NAME, "photo": big,
                                    "caption": "큰 사진 %d" % i})
    expect("큰 사진 %d 올리기 ok" % i, rr.get_json().get("ok") is True, rr.status_code)
r, n = read_count("/api/album")
expect("사진첩은 그래도 동작", r.get_json().get("ok") is True, r.status_code)
expect("사진이 큰 목록은 캐시에 담지 않는다",
       webapp.cache_get(webapp.TAG_ALBUM, "all") is None, len(webapp._CACHE))
webapp._CACHE.clear()

print()
print("%d개 확인 · 실패 %d건" % (CHECKED[0], len(FAIL)))
if FAIL:
    print("  - " + "\n  - ".join(FAIL))
    sys.exit(1)
print("전부 통과")
