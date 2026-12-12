"""AI 제품 상담소 점검 — 화면에서 실제로 물어보고 답이 오는지 본다.

확인하는 것
  1. 상담소 시트가 열리고 추천 질문(칩)을 누르면 답이 채워지는지
  2. 답이 한두 줄이 아니라 구조화된 상담(핵심·특징·먹는법·주의·가격)인지
  3. 실시간으로 확인한 amway.co.kr 가격과 출처 링크가 함께 뜨는지
  4. 후속 질문('그거 하루에 몇 정이에요?')이 앞 제품을 이어 받는지
  5. 상담 중 콘솔 오류 0건

실행: sh bench/ai.sh
"""
import sys
import time

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5064"
FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 1,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}

# 마지막 답변 상자와 그 아래 출처 줄을 읽는다
READ = """() => {
  const log = document.getElementById('aiLog');
  const boxes = [...log.querySelectorAll('.answer-box')];
  const last = boxes[boxes.length - 1];
  return {n: boxes.length, text: last ? last.innerText : '',
          log: log.innerText, sources: [...log.querySelectorAll('a')].map(a => a.href)};
}"""


def dismiss_push(page):
    """아이폰 사파리 탭에서는 첫 터치에 '홈 화면에 추가' 안내가 한 번 뜬다 — 치운다."""
    page.evaluate("() => { const n = document.getElementById('pushSheet'); if (n) n.remove(); }")


def wait_answer(page, n, timeout=45):
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = page.evaluate(READ)
        if st["n"] >= n and st["text"] and "…" not in st["text"] and len(st["text"]) > 60:
            return st
        page.wait_for_timeout(400)
    return page.evaluate(READ)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME,
                          args=["--use-gl=angle", "--use-angle=swiftshader",
                                "--enable-unsafe-swiftshader"])
    ctx = b.new_context(**IPHONE)
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    page.on("console", lambda m: errs.append("console:" + m.text)
            if m.type == "error" else None)

    page.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                           timeout=90000)
    page.fill("#nameInput", "상담점검이")
    page.click("#enterBtn")
    page.wait_for_function(
        "() => !document.getElementById('startScrim').classList.contains('open')",
        timeout=60000)

    # 첫 터치에 뜨는 알림 안내를 먼저 한 번 띄워 치운다 (안 그러면 첫 탭을 안내가 먹는다)
    page.touchscreen.tap(200, 400)
    page.wait_for_timeout(700)
    dismiss_push(page)

    print("== 1) 상담소 열기")
    page.evaluate("() => window.__w3d.zone.ai()")
    page.wait_for_timeout(400)
    title = page.evaluate("() => document.getElementById('sheetTitle').textContent")
    expect("상담소 시트 열림", "AI 제품 상담소" in title, title)
    chips = page.evaluate("() => [...document.querySelectorAll('[data-q]')].map(b => b.dataset.q)")
    expect("추천 질문 칩 있음", len(chips) >= 5, chips)
    print("  칩:", chips)

    print("== 2) 추천 질문 '더블엑스 어떻게 먹나요?'")
    t0 = time.time()
    page.click("[data-q='더블엑스 어떻게 먹나요?']")
    page.wait_for_timeout(400)
    dismiss_push(page)
    st = wait_answer(page, 1)
    print("  답변 %.1fs · %d자" % (time.time() - t0, len(st["text"])))
    expect("답변 도착", len(st["text"]) > 100, st["text"][:200])
    for word in ("핵심", "먹는 법", "주의"):
        expect("답변에 '%s' 항목" % word, word in st["text"])
    expect("실시간 가격 붙음", "지금 가격" in st["text"] and "원" in st["text"],
           st["text"][:400])
    expect("amway.co.kr 출처 링크", any("amway.co.kr" in u for u in st["sources"]),
           st["sources"])

    print("== 3) 후속 질문 '그거 하루에 몇 정이에요?'")
    dismiss_push(page)
    page.fill("#aiQ", "그거 하루에 몇 정이에요?")
    page.click("#aiAsk")
    st2 = wait_answer(page, 2)
    print("  답변 %d자" % len(st2["text"]))
    expect("후속 답변 도착", len(st2["text"]) > 40, st2["text"][:200])
    expect("앞 질문이 기록됨", "그거 하루에 몇 정이에요?" in st2["log"], st2["log"][:300])
    expect("후속 답변이 앞 제품(더블엑스) 기준",
           "더블엑스" in st2["text"].split("\n")[0] or "물어보신 부분" in st2["text"],
           st2["text"][:300])

    print("== 4) 고민으로 묻기 '눈에 좋은 영양제?'")
    dismiss_push(page)
    page.fill("#aiQ", "눈에 좋은 영양제?")
    page.click("#aiAsk")
    st4 = wait_answer(page, 3)
    print("  답변 %d자" % len(st4["text"]))
    expect("고민 컨설팅 답변 도착", len(st4["text"]) > 200, st4["text"][:200])
    for word in ("눈 건강", "비젼 헬스", "조합"):
        expect("답변에 '%s'" % word, word in st4["text"], st4["text"][:200])

    print("== 5) 제품이 아닌 질문")
    dismiss_push(page)
    page.fill("#aiQ", "오늘 점심 뭐 먹지")
    page.click("#aiAsk")
    st3 = wait_answer(page, 4)
    expect("되묻는 답변", "제품" in st3["text"] and len(st3["text"]) > 40,
           st3["text"][:200])

    print("== 6) 콘솔")
    expect("콘솔 오류 없음", not errs, errs[:3])
    ctx.close()
    b.close()

print("\n결과: %s" % ("모두 통과" if not FAIL else "실패 %d개" % len(FAIL)))
if FAIL:
    for f in FAIL:
        print("  ✗ " + f)
    sys.exit(1)
