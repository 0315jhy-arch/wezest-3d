"""한마디를 남겨도 '온라인 소통' 도장이 저절로 찍히지 않는지 점검한다.

  1. 한마디를 남기면 말풍선이 뜨고 안내 문구가 나오는지
  2. 그때 '온라인 소통' 도장이 체크되지 않는지 (화면 + 서버 둘 다)
  3. 도장판에서 직접 누르면 그때는 체크되는지 (자동 체크만 없앤 것)

실행: sh bench/hanmadi.sh
"""
import sys
import time

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5065"
NAME = "한마디점검이"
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

STAMP = """() => {
  const cells = [...document.querySelectorAll('#stampGrid .stamp')];
  const on = cells.find(c => c.textContent.includes('온라인 소통'));
  return {done: !!on && on.classList.contains('done'),
          count: document.getElementById('stampCount').textContent};
}"""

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
    page.fill("#nameInput", NAME)
    page.click("#enterBtn")
    page.wait_for_function(
        "() => !document.getElementById('startScrim').classList.contains('open')",
        timeout=60000)

    # 아이폰 사파리 탭은 첫 터치에 '홈 화면에 추가' 안내(z 9998)를 띄운다.
    # 그대로 두면 그 위에 뜬 모달의 버튼을 누를 수 없다 — 먼저 한 번 띄워 치운다.
    page.touchscreen.tap(200, 300)      # 존을 눌렀으면 시트가 열린다 — 같이 닫는다
    page.wait_for_timeout(800)
    page.evaluate("""() => {
      const n = document.getElementById('pushSheet'); if (n) n.remove();
      window.__w3d.zone.close();
    }""")

    print("== 1) 한마디 남기기")
    before = page.evaluate(STAMP)
    expect("시작할 때 온라인 소통 도장 꺼져 있음", not before["done"], before)
    page.evaluate("() => document.getElementById('talkBtn').click()")
    page.wait_for_function(
        "() => document.getElementById('modalScrim').classList.contains('open')",
        timeout=10000)
    bubble = "오늘도 화이팅 %d" % int(time.time())
    page.fill("#modalInput", bubble)
    page.click("#modalOk")
    toast = ""
    deadline = time.time() + 12       # 헤드리스는 프레임이 느려 이벤트가 늦게 처리된다
    while time.time() < deadline:
        toast = page.evaluate("() => document.getElementById('toast').textContent")
        if "남겼어요" in toast:
            break
        page.wait_for_timeout(250)
    print("  안내 문구:", toast)
    expect("한마디 남겼다는 안내", "남겼어요" in toast, toast)

    print("== 2) 온라인 소통 도장은 그대로 꺼져 있어야")
    after = page.evaluate(STAMP)
    expect("화면 도장이 자동으로 찍히지 않음", not after["done"], after)
    expect("도장 개수가 그대로", before["count"] == after["count"],
           {"before": before["count"], "after": after["count"]})
    srv = page.evaluate("""async () => {
      const r = await fetch('/api/board', {cache:'no-store'}).then(r => r.json());
      const me = (r.board.today_status || []).find(x => x.name === '%s');
      return me ? me.item_ids : null;
    }""" % NAME)
    expect("서버에도 online 이 없음", srv is not None and "online" not in srv, srv)

    print("== 3) 도장판에서 직접 누르면 찍혀야")
    page.evaluate("""() => {
      const cells = [...document.querySelectorAll('#stampGrid .stamp')];
      const on = cells.find(c => c.textContent.includes('온라인 소통'));
      on.click();
    }""")
    page.wait_for_timeout(1500)
    manual = page.evaluate(STAMP)
    expect("직접 누르면 체크됨", manual["done"], manual)

    expect("콘솔 오류 없음", not errs, errs[:3])
    ctx.close()
    b.close()

print("\n결과: %s" % ("모두 통과" if not FAIL else "실패 %d개" % len(FAIL)))
if FAIL:
    for f in FAIL:
        print("  ✗ " + f)
    sys.exit(1)
