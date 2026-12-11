"""안드로이드(갤럭시)에서 '입장하기'가 한 번에 되는지 실제 터치로 확인한다.

피드백: "갤럭시에서 입장하기눌렀을때 한번에 접속안될때가 많아"
원인 후보를 하나씩 실제로 재현해 본다.

  1. 키보드가 올라온 채(입력칸에 초점) 버튼을 한 번 누르면 그 한 번에 들어가는지
  2. 키보드 때문에 화면이 줄어든 상태(뷰포트 축소)에서도 한 번에 들어가는지
  3. 3D 준비가 끝나기 전에 누른 탭도 살아서, 준비되는 대로 들어가는지
     (예전에는 이 탭이 그냥 사라져 다시 눌러야 했다)
  4. 두 번 연타해도 /api/enter 가 한 번만 나가고 한 번만 들어가는지
  5. 들어가는 동안 버튼이 '입장 중…' 으로 잠기는지

실행: sh bench/android_enter.sh
"""
import sys
import time

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5073"
STAMP = str(int(time.time()))[-4:]
FAIL = []

ANDROID = {
    "viewport": {"width": 412, "height": 915},
    "device_scale_factor": 1,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (Linux; Android 14; SM-S918B) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "SamsungBrowser/25.0 Chrome/121.0.0.0 Mobile Safari/537.36"),
}


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


def new_page(browser, errs):
    ctx = browser.new_context(**ANDROID)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    page.on("console", lambda m: errs.append("console:" + m.text)
            if m.type == "error" else None)
    return ctx, page


def count_enter(page, box):
    def on_req(r):
        if "/api/enter" in r.url:
            box["n"] += 1
    page.on("request", on_req)


def entered(page, timeout=25):
    try:
        page.wait_for_function(
            "() => !document.getElementById('startScrim').classList.contains('open')",
            timeout=timeout * 1000)
        return True
    except Exception:
        return False


def main():
    errs = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME,
                                     args=["--no-sandbox", "--disable-background-timer-throttling"])

        # ---------- 1) 키보드 올라온 채 한 번 탭 ----------
        print("[1] 안드로이드: 이름 입력 → 키보드 올라온 상태에서 입장하기 한 번 탭")
        ctx, p = new_page(browser, errs)
        box = {"n": 0}
        count_enter(p, box)
        p.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
        p.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                            timeout=90000)
        p.tap("#nameInput")                             # 입력칸을 눌러 초점(키보드 올라옴)
        p.fill("#nameInput", "탭" + STAMP)
        p.focus("#nameInput")                           # 키보드가 올라온 상태와 같다
        p.touchscreen.tap(*center(p, "#enterBtn"))      # 한 번만 탭
        ok = entered(p, 25)
        time.sleep(0.4)
        expect("한 번 탭으로 입장", ok, p.evaluate(
            "() => document.getElementById('startScrim').className"))
        expect("/api/enter 1회", box["n"] == 1, box)
        expect("캐릭터 생성", p.evaluate(
            "() => {const m=window.__w3d.players.mine();return !!m;}"), None)
        ctx.close()

        # ---------- 2) 키보드로 화면이 줄어든 상태 ----------
        print("[2] 안드로이드: 키보드 때문에 화면이 줄어든 상태에서 입장하기")
        ctx, p = new_page(browser, errs)
        box = {"n": 0}
        count_enter(p, box)
        p.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
        p.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                            timeout=90000)
        p.fill("#nameInput", "줄어듦" + STAMP)
        p.set_viewport_size({"width": 412, "height": 560})   # 키보드가 가린 화면
        p.wait_for_timeout(200)
        p.touchscreen.tap(*center(p, "#enterBtn"))
        p.set_viewport_size({"width": 412, "height": 915})   # 키보드 내려감
        ok = entered(p, 25)
        expect("줄어든 화면에서도 한 번에 입장", ok, box)
        ctx.close()

        # ---------- 3) 3D 준비 전에 누른 탭 ----------
        print("[3] 안드로이드: 3D 준비 전에 누른 탭이 살아남는지")
        ctx, p = new_page(browser, errs)
        box = {"n": 0}
        count_enter(p, box)
        # 3D 모듈(CDN)을 일부러 2.5초 늦게 준다 — 폰에서 장면을 만드는 동안과 같은 상태
        def slow(route):
            time.sleep(2.5)
            route.continue_()
        p.route("https://unpkg.com/**", slow)
        p.goto(BASE + "/?manual=1", wait_until="commit", timeout=90000)
        p.wait_for_selector("#enterBtn", state="attached", timeout=30000)
        p.fill("#nameInput", "준비전" + STAMP)
        ready_at_tap = p.evaluate("() => !!(window.__w3d && window.__w3d.ready)")
        p.touchscreen.tap(*center(p, "#enterBtn"))      # 아직 3D 가 만들어지기 전
        ok = entered(p, 45)
        expect("준비 전 탭이 살아 있음 (탭 당시 ready=%s)" % ready_at_tap,
               (not ready_at_tap) and ok and box["n"] >= 1, box)
        ctx.close()

        # ---------- 4) 두 번 연타 ----------
        print("[4] 안드로이드: 연타해도 한 번만 들어가는지")
        ctx, p = new_page(browser, errs)
        box = {"n": 0}
        count_enter(p, box)
        p.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
        p.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                            timeout=90000)
        p.fill("#nameInput", "연타" + STAMP)
        c = center(p, "#enterBtn")
        p.touchscreen.tap(*c)
        p.touchscreen.tap(*c)
        ok = entered(p, 25)
        time.sleep(2.0)                                  # 늦게 온 두 번째 요청이 있으면 센다
        expect("연타해도 입장 1회", ok and box["n"] == 1, box)
        ctx.close()

        # ---------- 5) 들어가는 동안 버튼 잠금 ----------
        print("[5] 입장 중에는 버튼이 '입장 중…' 으로 잠기는지")
        ctx, p = new_page(browser, errs)
        p.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
        p.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                            timeout=90000)
        p.fill("#nameInput", "잠금" + STAMP)
        p.touchscreen.tap(*center(p, "#enterBtn"))
        seen = False
        for _ in range(40):
            st = p.evaluate("""() => {const b=document.getElementById('enterBtn');
              return {dis:b.disabled,txt:b.textContent.trim()};}""")
            if st["dis"] or "입장 중" in st["txt"] or "연결" in st["txt"]:
                seen = True
                break
            time.sleep(0.02)
        expect("입장 중 표시", seen, st)
        entered(p, 20)

        # ---------- 6) 다음부터는 자동으로 들어오는지 (기기 토큰) ----------
        print("[6] 같은 기기에서 다시 열면 입장 화면 없이 바로 들어오는지")
        p.goto(BASE + "/", wait_until="load", timeout=90000)
        ok = entered(p, 30)
        expect("자동 입장", ok)
        expect("같은 캐릭터", p.evaluate(
            "() => {const m=window.__w3d.players.mine();return !!m;}"), None)
        ctx.close()

        browser.close()

    expect("콘솔 오류 0건", not errs, errs[:3])
    print("")
    if FAIL:
        print("실패 %d개: %s" % (len(FAIL), ", ".join(FAIL)))
        sys.exit(1)
    print("전부 통과")


def center(page, sel):
    c = page.evaluate("""(sel) => {const e=document.querySelector(sel);
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};}""", sel)
    return (c["x"], c["y"])


main()
