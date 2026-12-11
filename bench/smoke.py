"""로컬 서버를 띄우고 주요 API 를 차례로 불러 기능이 그대로인지 확인한다.

bench/smoke.sh 가 서버를 띄운 뒤 이 파일을 돌린다.
"""
import json
import sys
import time

import requests

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5057"
FAIL = []

session = requests.Session()


def call(method, path, sess=None, **kw):
    url = BASE + path
    t0 = time.time()
    r = (sess or session).request(method, url, timeout=30, **kw)
    ms = (time.time() - t0) * 1000
    try:
        data = r.json()
    except Exception:
        data = {"_raw": r.text[:200]}
    print("%-6s %-28s %3d %6.0fms %s" % (method, path, r.status_code, ms,
                                         json.dumps(data, ensure_ascii=False)[:150]))
    return r, data, ms


def expect(label, cond, extra=""):
    if not cond:
        FAIL.append("%s %s" % (label, extra))
        print("  ✗ %s %r" % (label, extra))
    else:
        print("  ✓ " + label)


NAME = "점검이"
r, d, _ = call("POST", "/api/enter", json={"name": NAME, "cloth": 0x334455,
                                           "hair": 0x222222, "gender": "f"})
expect("enter ok", d.get("ok") is True, d)
token = d.get("token")
expect("enter token", bool(token))
expect("enter board", isinstance(d.get("board"), dict))
expect("enter profile", bool(d.get("profile")))

r, d, _ = call("GET", "/api/session?token=" + token)
expect("session found", d.get("found") is True)

r, d, _ = call("POST", "/api/presence", json={"name": NAME, "x": 1.5, "z": 2.5,
                                              "ry": 0.3, "sitting": False})
expect("presence ok", d.get("ok") is True and "others" in d)

# 두 사람이 서로 보이는지 (위치 메모리 계층) — 기기(쿠키)는 따로
N2 = "점검이둘"
sess2 = requests.Session()
call("POST", "/api/enter", sess2, json={"name": N2, "cloth": 0xaa3322,
                                       "hair": 0x112233, "gender": "m"})
r, d, _ = call("POST", "/api/presence", sess2, json={"name": N2, "x": 4.0, "z": -1.0,
                                                    "ry": 1.0})
expect("presence B ok", d.get("ok") is True)
r, d, _ = call("POST", "/api/presence", json={"name": NAME, "x": 1.5, "z": 2.5,
                                              "ry": 0.3})
other = [o for o in d.get("others", []) if o["name"] == N2]
expect("others has B", len(other) == 1, d.get("others"))
if other:
    expect("others B look", other[0]["cloth"] == 0xaa3322
           and other[0]["gender"] == "m", other[0])
    expect("others B pos", abs(other[0]["x"] - 4.0) < 0.01, other[0])

# 🟢 접속자 수 (본인 포함) — 들어오면 늘고 나가면 준다
expect("online counts both", d.get("online") == 2, d.get("online"))
expect("online names", sorted(n["name"] for n in d.get("names", [])) ==
       sorted([NAME, N2]), d.get("names"))

# 자전거 안장 높이(y)와 탑승 상태가 다른 사람에게 그대로 전달되는지
r, d, _ = call("POST", "/api/presence", sess2,
               json={"name": N2, "x": 4.0, "z": -1.0, "y": 1.96, "ry": 1.0,
                     "sitting": True, "bike": True})
r, d, _ = call("POST", "/api/presence", json={"name": NAME, "x": 1.5, "z": 2.5,
                                              "ry": 0.3})
other = [o for o in d.get("others", []) if o["name"] == N2]
if other:
    expect("others B height", abs(other[0]["y"] - 1.96) < 0.01, other[0])
    expect("others B bike", other[0]["bike"] is True and other[0]["sitting"] is True,
           other[0])

# 앱을 닫으면(leave) 바로 빠진다
call("POST", "/api/presence", sess2,
     json={"name": N2, "leave": True, "x": 4.0, "z": -1.0, "ry": 1.0})
r, d, _ = call("POST", "/api/presence", json={"name": NAME, "x": 1.5, "z": 2.5,
                                              "ry": 0.3})
expect("left removed", not any(o["name"] == N2 for o in d.get("others", [])), d)
expect("online after leave", d.get("online") == 1, d.get("online"))

r, d, _ = call("POST", "/api/cheer_msg", sess2, json={"name": N2, "to": NAME})
expect("cheer sent", d.get("ok") is True)
r, d, _ = call("POST", "/api/presence", json={"name": NAME, "x": 1.5, "z": 2.5,
                                              "ry": 0.3})
expect("cheer delivered", any(c["from"] == N2 for c in d.get("cheers", [])), d)

r, d, _ = call("GET", "/api/session?token=" + token)
expect("last_pos saved", (d.get("last_pos") or {}).get("x") == 1.5, d.get("last_pos"))

r, d, _ = call("POST", "/api/check", json={"name": NAME, "item": "book",
                                           "checked": True})
expect("check book", d.get("ok") is True and "book" in d.get("items", []))
r, d, _ = call("POST", "/api/check", json={"name": NAME, "item": "book",
                                           "checked": False})
expect("uncheck book", d.get("ok") is True and "book" not in d.get("items", []))

r, b1, _ = call("GET", "/api/board")
expect("board has status", any(x["name"] == NAME for x in b1["board"]["today_status"]))

# 캐시가 있어도 도장을 찍으면 바로 반영되어야 한다
call("POST", "/api/check", json={"name": NAME, "item": "audio", "checked": True})
r, b2, _ = call("GET", "/api/board")
row = [x for x in b2["board"]["today_status"] if x["name"] == NAME][0]
expect("board reflects new check at once", "audio" in row["item_ids"], row)

r, d, _ = call("POST", "/api/feed", json={"name": NAME, "text": "점검 피드", "kind": "feed"})
expect("feed post", d.get("ok") is True)
r, d, _ = call("GET", "/api/feed")
expect("feed list has post", any(p["text"] == "점검 피드" for p in d.get("posts", [])))

r, d, _ = call("GET", "/api/shop?name=" + NAME)
expect("shop", d.get("ok") is True and len(d.get("items", [])) > 10)

r, d, _ = call("POST", "/api/shop/equip", json={"name": NAME, "kind": "accessory",
                                                "id": "ribbon"})
expect("equip", d.get("ok") is True or d.get("ok") is False)

for p in ["/api/rankings", "/api/zones", "/api/promotions", "/api/awards",
          "/api/wishes", "/api/album", "/api/reviews", "/api/soop"]:
    r, d, _ = call("GET", p + ("?name=" + NAME if p in ("/api/soop",) else ""))
    expect(p + " ok", r.status_code == 200 and d.get("ok") is True)

r, d, _ = call("GET", "/api/item_memo?name=" + NAME)
expect("item_memo", r.status_code == 200)

r, d, _ = call("GET", "/api/push/status?name=" + NAME)
expect("push status", r.status_code == 200)

r, d, _ = call("GET", "/api/health")
expect("health", d.get("ok") is True and d.get("db"))

r, d, _ = call("GET", "/")
expect("index served", r.status_code == 200 and "WEZEST" in r.text)
r, d, _ = call("GET", "/sw.js")
expect("sw.js served", r.status_code == 200 and "addEventListener" in r.text)
r, d, _ = call("GET", "/push-client.js")
expect("push-client.js served", r.status_code == 200)

print()
if FAIL:
    print("실패 %d건:" % len(FAIL))
    for f in FAIL:
        print("  - " + f)
    sys.exit(1)
print("전부 통과")
