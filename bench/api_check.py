"""API 점검 — 약속 같이하기 코인(+1 / 취소 -1), AI 상담 답변, presence act.

실행: python3 bench/api_check.py http://127.0.0.1:8070
"""
import json
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8070"
FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


def call(path, payload=None, timeout=90):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def coins(name):
    shop = call("/api/shop?name=" + urllib.parse.quote(name))
    return shop.get("coins")


import urllib.parse  # noqa: E402

print("== 1) 약속 같이하기 코인 +1 / 취소 -1")
NAME = "코인점검이"
call("/api/check", {"name": NAME, "item": "meeting", "checked": True})  # 다른 코인 경로 확인용
before = coins(NAME)
sess = call("/api/zone_session", {"name": "약속주인", "zone": "cafe",
                                  "time": "오늘 밤 8시", "title": "것모닝 같이"})
sid = sess["session"]["id"]
r1 = call("/api/zone_join", {"name": NAME, "id": sid})
expect("같이하기 응답 joined", r1.get("joined") is True, r1)
expect("같이하기 코인 +1", r1.get("earned") == 1, r1)
expect("잔액이 정확히 1 증가", coins(NAME) == before + 1, (before, coins(NAME)))
r2 = call("/api/zone_join", {"name": NAME, "id": sid})     # 같은 약속 다시 → 취소
expect("취소 응답 joined=false", r2.get("joined") is False, r2)
expect("취소 시 코인 -1", r2.get("earned") == -1, r2)
expect("잔액이 원래대로", coins(NAME) == before, (before, coins(NAME)))
r3 = call("/api/zone_join", {"name": NAME, "id": sid})     # 다시 같이하기 → +1
expect("다시 같이하기 +1", r3.get("earned") == 1, r3)
r4 = call("/api/zone_join", {"name": NAME, "id": sid})
expect("다시 취소 -1", r4.get("earned") == -1, r4)
expect("잔액 0 미만 없음", coins(NAME) >= 0, coins(NAME))

# 약속을 새로 열어도 약속마다 1개인지
s2 = call("/api/zone_session", {"name": "약속주인", "zone": "ride",
                                "time": "내일 아침", "title": "라이드 같이"})
sid2 = s2["session"]["id"]
a = call("/api/zone_join", {"name": NAME, "id": sid2})
b = call("/api/zone_join", {"name": NAME, "id": sid})
expect("약속마다 각각 +1", a.get("earned") == 1 and b.get("earned") == 1, (a, b))

print("== 2) AI 상담소 — 유산균·치약 세부 질문")
q1 = "유산균 몇살아이부터먹여도되나요?"
q2 = "암웨이 치약은 1세트에 몇개들어있나요?"
a1 = call("/api/ask", {"question": q1}, timeout=120)
a2 = call("/api/ask", {"question": q2}, timeout=120)
t1, t2 = a1.get("answer", ""), a2.get("answer", "")
print("  Q1 답변:", t1.replace("\n", " | ")[:400])
print("  Q2 답변:", t2.replace("\n", " | ")[:400])
expect("Q1 제품이 프로바이오틱스", a1.get("product") == "프로바이오틱스", a1.get("product"))
expect("Q1 연령 문장 포함", "연령" in t1 and "어린이" in t1, t1[:300])
expect("Q1 하루 1포", "1일 1회 1포" in t1 or "하루 1포" in t1, t1[:300])
expect("Q2 제품이 글리스터", a2.get("product") == "글리스터", a2.get("product"))
expect("Q2 세트 개수(4개입)", "4개입" in t2, t2[:400])
expect("Q2 6개입 안내", "6개입" in t2, t2[:400])

print("== 3) presence — 퀸쿡존 act=cook 이 다른 사람에게 전달")
call("/api/presence", {"name": "요리하나", "x": -17, "z": 15, "ry": 0,
                       "sitting": True, "bike": False, "act": "cook"})
r = call("/api/presence", {"name": "구경꾼", "x": 0, "z": 0, "ry": 0})
others = {o["name"]: o for o in r.get("others", [])}
expect("다른 사람에게 act=cook", others.get("요리하나", {}).get("act") == "cook", others)
call("/api/presence", {"name": "요리하나", "x": -17, "z": 15, "ry": 0,
                       "sitting": False, "bike": False, "act": ""})
r = call("/api/presence", {"name": "구경꾼", "x": 0, "z": 0, "ry": 0})
others = {o["name"]: o for o in r.get("others", [])}
expect("일어나면 act 비움", others.get("요리하나", {}).get("act") == "", others)

print("\n결과: %s" % ("모두 통과" if not FAIL else "실패 %d개" % len(FAIL)))
for f in FAIL:
    print("  ✗ " + f)
sys.exit(1 if FAIL else 0)
