"""AI 제품 상담소(/api/ask) 품질 점검 — 엉뚱한 제품이 나오지 않는지 20가지 이상 질문.

실행: sh bench/ask_quality.sh
"""
import json
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5069"
FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


def ask(question, history=None):
    payload = {"question": question}
    if history:
        payload["history"] = history
    req = urllib.request.Request(
        BASE + "/api/ask", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


# 맞는 제품이 잡혀야 하는 질문
RIGHT = [
    ("유산균 몇 살부터 먹여도 되나요?", "프로바이오틱스"),
    ("치약 1세트에 몇 개 들어있어요?", "글리스터"),
    ("더블엑스 가격 얼마예요?", "더블엑스"),
    ("더블엑스 어떻게 먹어요?", "더블엑스"),
    ("오메가3 하루에 몇 알 먹어요?", "뉴트리 마린 오메가-3"),
    ("L.O.C. 희석 비율 알려줘", "L.O.C."),
    ("비타민C 추천해줘", "아세로라 C"),
    ("아티스트리 크림 어떤 게 좋아요?", "아티스트리"),
    ("설거지 세제 뭐가 좋아요?", "디쉬 드랍스"),
    ("방이 건조한데 가습기 필요해요", "옵티미스트"),
    ("미세먼지 때문에 공기청정기 알아봐요", "엣모스피어 스카이"),
    ("이스프링 정수기 어떤가요", "이스프링"),
    ("더마아키텍트 써 보려고요", "더마아키텍트"),
    ("리플렉서 발마사지기 어때요", "리플렉서 1699"),
    ("밀크씨슬 간에 좋아요?", "밀크씨슬 이엑스"),
    ("에키네시아는 누가 먹나요?", "이뮤니티 에키네시아"),
    ("아침 단백질 푸로틴 어떤가요", "뉴트리 파이토 푸로틴"),
    ("칼맥 디 하루 몇 정이에요", "칼맥 디"),
    ("밸런스 위드인 슬림핏 차이", "밸런스 위드인"),
    ("퀸 냄비로 요리하려면", "퀸"),
    ("치약이랑 오메가 같이 써도 되나요", "글리스터"),
]

# 제품이 잡히면 안 되는 질문 (엉뚱한 답의 원인)
NOT_A_PRODUCT = [
    "옷장 리본 어떻게 사요?",
    "시간 있을 때 알려줘",
    "사장님이랑 상담했어요",
    "간식으로 뭐가 좋아요",
    "성장하고 싶어요",
    "도장이 안 찍혀요",
    "오늘 날씨 어때?",
    "물어볼 게 있는데",
    "10코어 뭐예요",
    "ㅇㅇ",
    "고장났어요",
    "중간에 물 한 잔 마셨어요",
    "사진 찍는 법 알려줘",
]


def main():
    print("== 맞는 제품이 나와야 하는 질문 ==")
    for q, want in RIGHT:
        d = ask(q)
        got = d.get("product") or ""
        ok = got == want
        if not ok and q.startswith("치약이랑 오메가"):
            ok = got in ("글리스터", "뉴트리 마린 오메가-3")
        expect("%s → %s" % (q, want), ok, got)
        if q.startswith("치약이랑 오메가"):
            expect(" 두 제품을 함께 짚어 준다",
                   all(x in (d.get("answer") or "") for x in ("글리스터", "오메가")),
                   (d.get("answer") or "")[:80])

    print("== 제품이 잡히면 안 되는 질문 ==")
    for q in NOT_A_PRODUCT:
        d = ask(q)
        expect("%s → 제품 없음" % q, not d.get("product"), d.get("product"))
        ans = d.get("answer") or ""
        expect("  엉뚱한 제품 상담이 아니다", not ans.startswith("💛 ") or "상담" not in ans[:12],
               ans[:40])

    print("== 앱 사용법은 앱 안내로 ==")
    for q, want in (("옷장 리본 어떻게 사요?", "더보기"),
                    ("도장이 안 찍혀요", "도장"),
                    ("10코어 뭐예요", "10코어")):
        d = ask(q)
        expect("%s → 앱 안내 문장" % q, want in (d.get("answer") or ""),
               (d.get("answer") or "")[:80])

    print("== 앞 대화를 이어 받는 후속 질문 ==")
    hist = [{"q": "더블엑스 어떻게 먹어요?", "a": "하루 1회...", "product": "더블엑스"}]
    d = ask("그거 하루에 몇 정이에요?", hist)
    expect("후속 질문이 더블엑스로 이어진다", d.get("product") == "더블엑스", d.get("product"))
    hist2 = [{"q": "유산균 뭐예요?", "a": "프로바이오틱스...", "product": "프로바이오틱스"}]
    d2 = ask("그거 가격은요?", hist2)
    expect("가격 후속 질문도 같은 제품", d2.get("product") == "프로바이오틱스", d2.get("product"))

    print()
    if FAIL:
        print("실패 %d건: %s" % (len(FAIL), FAIL))
        sys.exit(1)
    print("모두 통과")


if __name__ == "__main__":
    main()
