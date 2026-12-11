"""도장판·입장 반응 속도 점검 (헤드리스 크롬, 아이폰 크기).

확인하는 것
  1. 페이지 로드 중 콘솔/페이지 오류 0건
  2. '📋 10코어 판'을 누르면 **기다리지 않고 즉시** 시트가 열리는지 (ms)
  3. 시트에서 도장을 누르면 진행률·코인·줄 색이 **즉시** 바뀌는지 (ms),
     잠시 뒤 서버 값과 같아지는지
  4. 연타(빠르게 5번) 후에도 도장 상태가 서버와 어긋나지 않는지
  5. 기기 토큰으로 다시 열었을 때 입장 화면 없이 들어가는지

로컬 서버(SQLite)라 서버 왕복은 빠르다 → 여기서는 '화면이 기다리지 않는가'를 본다.
운영(Neon 왕복 0.3~0.7초)에서의 차이는 bench/prod_check.py 로 잰다.

실행: sh bench/reaction.sh
"""
import json
import sys
import time

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5059"
NAME = "반응이"
FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 3,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}

# 시트를 여는 시간을 브라우저 안에서 직접 잰다 (클릭 → .open 클래스까지)
MEASURE_OPEN = """() => {
  const t0 = performance.now();
  document.getElementById('stampBtn').click();
  const open = document.getElementById('sheetScrim').classList.contains('open');
  return {open, ms: performance.now() - t0,
          rows: document.querySelectorAll('#sheetBody [data-row]').length};
}"""

MEASURE_CHECK = """() => {
  const t0 = performance.now();
  const btn = document.querySelector('#sheetBody [data-row="book"] .chk');
  btn.click();
  return {ms: performance.now() - t0,
          done: document.querySelector('#sheetBody [data-row="book"]').classList.contains('done'),
          head: document.querySelector('#sheetBody .core-head .n').textContent,
          coins: document.getElementById('coinBadge').textContent,
          panel: document.getElementById('stampCount').textContent};
}"""

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME,
                          args=["--use-gl=angle", "--use-angle=swiftshader",
                                "--enable-unsafe-swiftshader"])
    ctx = b.new_context(**IPHONE)
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)

    t0 = time.time()
    page.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true", timeout=90000)
    print("첫 화면 준비: %.2fs" % (time.time() - t0))
    expect("로드 중 오류 없음", not errs, errs[:3])

    page.fill("#nameInput", NAME)
    page.click("#enterBtn")
    page.wait_for_function("() => !document.getElementById('startScrim').classList.contains('open')",
                           timeout=60000)
    print("입장까지: %.2fs" % (time.time() - t0))
    expect("입장 후 오류 없음", not errs, errs[:3])
    expect("도장판 패널 보임", page.is_visible("#stampPanel"))

    opened = page.evaluate(MEASURE_OPEN)
    print("도장판 열기: %.1fms" % opened["ms"], opened)
    expect("시트가 즉시 열림 (80ms 이내)", opened["open"] and opened["ms"] < 80, opened)
    expect("10줄 그려짐", opened["rows"] == 10, opened["rows"])

    chk = page.evaluate(MEASURE_CHECK)
    print("도장 누르기: %.1fms" % chk["ms"], chk)
    expect("누르자마자 줄이 완료로 바뀜", chk["done"] is True, chk)
    expect("누르자마자 진행률 1/10", chk["head"].strip() == "1/10", chk)
    expect("누르자마자 코인 +1", "🪙 1" in chk["coins"], chk)
    expect("누르자마자 패널 숫자 1", chk["panel"] == "1", chk)

    time.sleep(1.2)   # 서버 응답 반영
    state = page.evaluate("""async () => {
      const r = await fetch('/api/item_memo?name=' + encodeURIComponent('%s'));
      const b = await fetch('/api/board');
      return {memo: await r.json(), board: await b.json()};
    }""" % NAME)
    row = [x for x in state["board"]["board"]["today_status"] if x["name"] == NAME]
    expect("서버에도 책 읽기 도장", bool(row) and "book" in row[0]["item_ids"], row)
    expect("서버 응답 뒤 화면 그대로", page.evaluate(
        "() => document.getElementById('stampCount').textContent") == "1")

    # 메모 — 완료된 줄의 '메모' → 적고 저장하면 도장판 그 줄에 바로 보임
    #   (시트가 미끄러져 올라오는 애니메이션 중이라 좌표 클릭은 흔들린다 → 요소 클릭으로)
    page.evaluate("""() => {
      document.querySelector('#sheetBody [data-row="book"] .memo-btn').click();
      document.getElementById('memoText').value = '오늘 30쪽 읽음';
      document.getElementById('memoSave').click();
    }""")
    time.sleep(1.0)
    memo_txt = page.evaluate(
        '() => (document.querySelector(\'#sheetBody [data-row="book"] .memo\')||{}).textContent||\'\'')
    expect("메모 저장 후 그 줄에 보임", "오늘 30쪽 읽음" in memo_txt, memo_txt)
    memo_api = page.evaluate(
        "async () => (await (await fetch('/api/item_memo?name=' + encodeURIComponent('%s'))).json())" % NAME)
    expect("메모가 서버에도 저장됨", (memo_api.get("memos") or {}).get("book") == "오늘 30쪽 읽음", memo_api)

    # 연타 — 같은 줄을 5번 빠르게 (켜짐/꺼짐이 번갈아)
    page.evaluate("""() => { const btn = document.querySelector('#sheetBody [data-row="book"] .chk');
      for (let i = 0; i < 5; i++) btn.click(); }""")
    time.sleep(2.0)
    local = page.evaluate("() => document.getElementById('stampCount').textContent")
    board = page.evaluate("async () => (await (await fetch('/api/board')).json())")
    row = [x for x in board["board"]["today_status"] if x["name"] == NAME]
    server_n = row[0]["n"] if row else 0
    expect("연타 후 화면과 서버가 같음", int(local) == server_n, {"local": local, "server": server_n})
    page.click("#sheetClose")

    # 기기 토큰으로 다시 열기 (자동 로그인)
    errs.clear()
    t1 = time.time()
    page.goto(BASE + "/", wait_until="load", timeout=90000)
    try:
        page.wait_for_function(
            "() => !document.getElementById('startScrim').classList.contains('open')",
            timeout=30000)
        auto = True
    except Exception:
        auto = False
    print("자동 로그인 입장까지: %.2fs" % (time.time() - t1))
    expect("입장 화면 없이 자동 로그인", auto)
    expect("자동 로그인 오류 없음", not errs, errs[:3])
    page.screenshot(path="bench/results/reaction_auto.png", animations="disabled")
    ctx.close()
    b.close()

print()
if FAIL:
    print("실패: " + ", ".join(FAIL))
    sys.exit(1)
print("전부 통과")
