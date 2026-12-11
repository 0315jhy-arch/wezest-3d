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


def call(method, path, **kw):
    url = BASE + path
    t0 = time.time()
    r = session.request(method, url, timeout=30, **kw)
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
        print("  ✗ " + label + " " + extra)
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
