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

    # --- 건강 고민·부위·목적별 컨설팅 (제품 이름 없이 물어도) ------------------
    print("== 고민 컨설팅 (제품명 없이) ==")
    CONSULT = [
        ("눈에 좋은 영양제?", "eye", ("비젼 헬스",), ("오메가-3", "아세로라")),
        ("자궁에 좋은 제품 뭐 있어요?", "woman", ("지엘에이",), ("아이언 폴릭", "칼맥")),
        ("피곤할 때 영양제 조합 추천해줘", "fatigue", ("더블엑스",), ("비타민 비", "밀크씨슬")),
        ("면역력 챙기려면?", "immune", ("에키네시아",), ("아세로라", "프로바이오틱스")),
        ("다이어트 영양제 구성", "diet", ("슬림스마트",), ("바디키", "화이버")),
        ("장이 안 좋은데 뭐 먹지", "gut", ("프로바이오틱스",), ("화이버", "엔자임")),
        ("무릎이 시큰한데 영양제", "bone", ("칼맥",), ("조인트 가드",)),
        ("콜레스테롤 신경 쓰여", "blood", ("오메가",), ("코큐텐", "키토산")),
        ("피부 탄력 영양제", "skin", ("콜라겐",), ("세라마이드", "아세로라")),
        ("아이 키 크는데 뭐 먹이지", "kids", ("뉴트리키즈",), ("오메가-3 젤리",)),
        ("잠을 잘 못 자겠어", "sleep", ("굿 슬립",), ("마그네슘",)),
        ("숙취에 좋은 영양제", "liver", ("밀크씨슬",), ("비타민 비",)),
    ]
    for q, key, must, also in CONSULT:
        d = ask(q)
        ans = d.get("answer") or ""
        expect("%s → %s 컨설팅" % (q, key), d.get("concern") == key, d.get("concern"))
        expect("  추천 제품이 실제 제품명", all(w in ans for w in must), ans[:90])
        expect("  조합·주의·가격 틀을 갖춘다",
               all(w in ans for w in ("조합", "주의")) and ("원" in ans or "가격" in ans),
               ans[:90])
        if also:
            expect("  같이 볼 제품도 짚어 준다", any(w in ans for w in also), ans[:120])

    print("== 컨설팅 뒤 후속 질문 ==")
    chist = [{"q": "눈에 좋은 영양제?", "a": "💛 눈 건강 — 이렇게 골라 보세요",
              "product": "", "concern": "eye"}]
    d = ask("그럼 그거 가격은 얼마예요?", chist)
    expect("고민 대화 뒤 가격 질문이 이어진다", d.get("concern") == "eye", d.get("concern"))
    expect("  가격이 실제로 붙는다", "원" in (d.get("answer") or ""), (d.get("answer") or "")[:120])
    d = ask("같이 먹으면 좋은 거 더 있어요?", chist)
    expect("고민 대화 뒤 추가 조합 질문", d.get("concern") == "eye" and "추가" in (d.get("answer") or ""),
           (d.get("answer") or "")[:120])

    print("== 지어내지 않기 ==")
    d = ask("두통이 자주 나는데 영양제 있을까")
    ans = d.get("answer") or ""
    expect("공식 분류에 없는 고민은 없다고 말한다",
           ("없었" in ans or "없어요" in ans) and not d.get("product"), ans[:100])
    d = ask("간에 좋은 영양제 뭐야")
    expect("제품명 대신 고민으로 물어도 조합을 준다", d.get("concern") == "liver", d.get("concern"))

    print()
    if FAIL:
        print("실패 %d건: %s" % (len(FAIL), FAIL))
        sys.exit(1)
    print("모두 통과")


if __name__ == "__main__":
    main()
