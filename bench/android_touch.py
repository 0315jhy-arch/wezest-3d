"""안드로이드에서 '다른 사람 캐릭터 눌러 응원하기'가 되는지 실제 터치로 점검한다.

확인하는 것
  1. 안드로이드 크롬(터치)에서 다른 사람 캐릭터를 눌렀을 때 응원 시트가 열리는지
  2. 손가락이 조금 흔들린 탭(3·8·14·18px)에서도 눌린 것으로 보는지 — 안드로이드
     터치는 아이폰보다 흔들림이 커서, 드래그 판정 임계값이 작으면 탭이 드래그로
     먹혀 캐릭터 클릭이 통째로 무시된다
  3. 응원 시트의 '응원하기'를 누르면 상대 화면에 응원이 도착하는지
  4. 같은 조작이 아이폰 크기·UA에서도 똑같이 되는지 (두 기기 기능 동일)
  5. 시트 열기·닫기·터치 이동·핀치 줌이 두 기기에서 같은지

실행: sh bench/android_touch.sh
"""
import sys
import time

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5063"
STAMP = str(int(time.time()))[-5:]
FAIL = []


def is_cheer_sheet(st):
    return bool(st and st.get("open") and "응원하기" in st.get("text", ""))


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


# 헤드리스 크로미움은 소프트웨어로 그려서 화면 배율을 3으로 두면 2~3fps 로
# 떨어져 카메라 추적이 느려진다. 터치 좌표는 CSS 픽셀 기준이라 배율은 1로 둔다.
IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 1,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}

ANDROID = {
    "viewport": {"width": 412, "height": 915},
    "device_scale_factor": 1,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (Linux; Android 14; Pixel 8) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/126.0.0.0 Mobile Safari/537.36"),
}

SAMSUNG = dict(ANDROID, user_agent=(
    "Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 "
    "(KHTML, like Gecko) SamsungBrowser/25.0 Chrome/121.0.0.0 "
    "Mobile Safari/537.36"))


def enter(context, name, label):
    page = context.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    page.on("console", lambda m: errs.append("console:" + m.text)
            if m.type == "error" else None)
    page.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                           timeout=90000)
    page.fill("#nameInput", name)
    page.click("#enterBtn")
    page.wait_for_function(
        "() => !document.getElementById('startScrim').classList.contains('open')",
        timeout=60000)
    # 입장 인트로(3.6초 연출)가 끝나야 카메라가 내 캐릭터를 따라간다
    page.wait_for_function("() => !window.__w3d.players.intro()", timeout=20000)
    print("%s 입장 완료 (%s)" % (label, name))
    return page, errs


def walk_to(page, x, z, ry=0.0):
    page.evaluate("""([x, z, ry]) => {
      const me = window.__w3d.players.me();
      me.group.position.set(x, 0, z); me.group.rotation.y = ry;
      window.__w3d.players.sync();
      window.__w3d.players.focus();     // 카메라를 바로 새 자리로 (헤드리스는 프레임이 느리다)
    }""", [x, z, ry])
    page.wait_for_timeout(500)


def screen_of(page, name, y=1.15):
    return page.evaluate("([n, y]) => window.__w3d.players.screenOf(n, y)", [name, y])


def page_width(page):
    return page.evaluate("() => innerWidth")


def page_height(page):
    return page.evaluate("() => innerHeight")


def settle(page, name, tries=40):
    """헤드리스는 프레임이 느려 카메라가 천천히 따라온다. 화면 좌표가 두 번 연속
    같아질 때까지 기다린 뒤에 누른다 — 안 그러면 누르는 사이에 캐릭터가 움직여
    테스트가 앱 문제가 아닌 이유로 실패한다."""
    last = None
    for _ in range(tries):
        pos = screen_of(page, name)
        if pos and last and abs(pos["x"] - last["x"]) < 1.5 \
           and abs(pos["y"] - last["y"]) < 1.5:
            return page.evaluate("([x, y]) => window.__w3d.players.pick(x, y)",
                                 [pos["x"], pos["y"]])
        last = pos
        page.wait_for_timeout(400)
    return None


def tap_events(page, x, y, jitter=0.0, steps=3, hold=60, timeout=25):
    """터치 탭을 CDP 로 직접 보낸다. jitter 만큼 손가락이 흔들린 탭을 만든다.

    헤드리스는 3D 화면을 소프트웨어로 그려서 한 프레임이 오래 걸린다. 입력 이벤트가
    화면에 닿기까지 몇 초씩 걸리므로, pointerup 이 실제로 처리될 때까지 기다린다."""
    page.evaluate("() => { window.__w3d.players.lastTap = null; }")
    cdp = page.context.new_cdp_session(page)
    def touch(kind, pts):
        cdp.send("Input.dispatchTouchEvent", {
            "type": kind,
            "touchPoints": [{"x": px, "y": py, "id": 1} for px, py in pts]})
    touch("touchStart", [(x, y)])
    for i in range(1, steps + 1):
        off = jitter * i / steps
        touch("touchMove", [(x + off * 0.7, y + off * 0.7)])
    page.wait_for_timeout(hold)
    touch("touchEnd", [])
    deadline = time.time() + timeout
    info = None
    while time.time() < deadline:
        info = page.evaluate("() => window.__w3d.players.lastTap || null")
        if info:
            break
        time.sleep(0.2)
    page.wait_for_timeout(150)
    cdp.detach()
    return info


def sheet_state(page):
    return page.evaluate("""() => ({
      open: document.getElementById('sheetScrim').classList.contains('open'),
      title: document.getElementById('sheetTitle').textContent,
      text: document.getElementById('sheetBody').innerText.slice(0, 200),
    })""")


def close_sheet(page):
    page.evaluate("() => window.__w3d.zone.close()")
    page.wait_for_timeout(150)


def have_partner(page, name, tries=40):
    for _ in range(tries):
        page.evaluate("() => window.__w3d.players.sync()")
        if page.evaluate("(n) => window.__w3d.players.remotes.has(n)", name):
            return True
        time.sleep(0.25)
    return False


def cheer_tap(page, partner, jitter=0.0):
    """상대 캐릭터를 눌러 응원 시트가 열리는지. (시트상태, 좌표)"""
    close_sheet(page)
    picked = settle(page, partner)
    pos = screen_of(page, partner)
    if not pos or not pos.get("onScreen"):
        return None, dict(pos or {}, pick=picked)
    tapinfo = tap_events(page, pos["x"], pos["y"], jitter=jitter)
    return sheet_state(page), dict(pos, tap=tapinfo)


def run():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME,
                              args=["--use-gl=angle", "--use-angle=swiftshader",
                                    "--enable-unsafe-swiftshader"])

        # ---------- 1부: 아이폰 + 안드로이드 ----------
        ctx_ip = b.new_context(**IPHONE)
        ctx_an = b.new_context(**ANDROID)
        name_ip = "터치아이" + STAMP
        name_an = "터치안드" + STAMP
        ip, err_ip = enter(ctx_ip, name_ip, "아이폰")
        an, err_an = enter(ctx_an, name_an, "안드로이드")

        # 안드로이드 사용자를 먼저 세우고, 아이폰 사용자를 그 2m 앞·옆에 세운다
        walk_to(an, 2.6, -16.0, -0.2)
        walk_to(ip, 1.6, -18.0, 3.0)
        print("\n== 1) 캐릭터가 서로 보이는지")
        expect("안드로이드 화면에 아이폰 캐릭터 있음", have_partner(an, name_ip))
        expect("아이폰 화면에 안드로이드 캐릭터 있음", have_partner(ip, name_an))
        pos = screen_of(an, name_ip)
        print("  안드로이드에서 본 아이폰 캐릭터 화면좌표:", pos)
        print("  안드로이드 카메라:", an.evaluate("() => window.__w3d.players.cam()"))

        print("\n== 2) 안드로이드에서 흔들림별 탭 (드래그 오인 임계값)")
        for jitter in (0.0, 3.0, 8.0, 14.0, 18.0):
            st, pos = cheer_tap(an, name_ip, jitter=jitter)
            opened = is_cheer_sheet(st)
            print("  흔들림 %4.1fpx → %s · 제목 %r"
                  % (jitter, "시트 열림" if opened else "안 열림",
                     st["title"] if st else None))
            expect("안드로이드 흔들림 %.0fpx 탭에서 응원 시트 열림" % jitter,
                   opened, {"pos": pos, "sheet": st})
        close_sheet(an)

        print("\n== 3) 응원 보내기 → 아이폰 화면에 도착")
        st, pos = cheer_tap(an, name_ip)
        expect("응원 시트 열림", is_cheer_sheet(st), st)
        if st and st["open"]:
            an.click("#cheerSendBtn")
            an.wait_for_timeout(300)
            got = False
            deadline = time.time() + 8
            while time.time() < deadline:
                ip.evaluate("() => window.__w3d.players.sync()")
                t = ip.evaluate("() => document.getElementById('toast').textContent")
                if "응원" in t:
                    got = True
                    break
                time.sleep(0.3)
            expect("아이폰에 응원 도착", got)
        close_sheet(an)

        print("\n== 4) 아이폰에서 같은 조작 (동일 동작 확인)")
        st, pos = cheer_tap(ip, name_an, jitter=8.0)
        print("  아이폰에서 본 안드로이드 캐릭터 화면좌표:", pos)
        expect("아이폰 흔들림 8px 탭에서도 응원 시트 열림", is_cheer_sheet(st), st)
        close_sheet(ip)

        print("\n== 5) 빈 바닥을 누르면 그쪽으로 걸어가는지 (사람 캐릭터 잡기와 구분)")
        for label, page in (("안드로이드", an), ("아이폰", ip)):
            close_sheet(page)
            start = page.evaluate("() => window.__w3d.players.me().group.position.toArray()")
            reached, picked = False, None
            for pt in ((page_width(page) // 2, int(page_height(page) * 0.78)),
                       (int(page_width(page) * 0.32), int(page_height(page) * 0.72)),
                       (int(page_width(page) * 0.68), int(page_height(page) * 0.72))):
                picked = page.evaluate("([x, y]) => window.__w3d.players.pick(x, y)", list(pt))
                if picked and picked.get("hits"):
                    continue          # 존·좌석·캐릭터를 눌렀다 — 다른 자리로
                tap_events(page, pt[0], pt[1])
                page.wait_for_timeout(2500)
                now = page.evaluate("() => window.__w3d.players.me().group.position.toArray()")
                if abs(now[0] - start[0]) + abs(now[2] - start[2]) > 0.2:
                    reached = True
                    break
            expect("%s 빈 바닥 탭 → 걸어감" % label, reached,
                   {"start": start, "picked": picked})

        print("\n== 6) 두 기기 공통 기능 — 터치 이동·핀치 줌·존 시트")
        for label, page in (("안드로이드", an), ("아이폰", ip)):
            cdp = page.context.new_cdp_session(page)
            before = page.evaluate("() => window.__w3d.camera.position.toArray()")
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart",
                     "touchPoints": [{"x": 200, "y": 520, "id": 1}]})
            for i in range(1, 5):
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove",
                         "touchPoints": [{"x": 200 + i * 10, "y": 520, "id": 1}]})
                page.wait_for_timeout(20)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            page.wait_for_timeout(300)
            cdp.detach()
            after = page.evaluate("() => window.__w3d.camera.position.toArray()")
            moved = sum(abs(a - c) for a, c in zip(before, after)) > 0.3
            expect("%s 터치 드래그로 카메라 회전" % label, moved,
                   {"before": before, "after": after})

            cdp = page.context.new_cdp_session(page)
            before = page.evaluate("() => window.__w3d.camera.position.toArray()")
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [
                {"x": 150, "y": 460, "id": 1}, {"x": 250, "y": 460, "id": 2}]})
            for i in range(1, 5):
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [
                    {"x": 150 - i * 8, "y": 460, "id": 1},
                    {"x": 250 + i * 8, "y": 460, "id": 2}]})
                page.wait_for_timeout(20)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            page.wait_for_timeout(300)
            cdp.detach()
            after = page.evaluate("() => window.__w3d.camera.position.toArray()")
            zoomed = sum(abs(a - c) for a, c in zip(before, after)) > 0.3
            expect("%s 두 손가락 핀치로 줌" % label, zoomed,
                   {"before": before, "after": after})

            page.evaluate("() => window.__w3d.zone.open('cafe')")
            page.wait_for_timeout(300)
            title = page.evaluate(
                "() => document.getElementById('sheetTitle').textContent")
            expect("%s 존 시트 열기" % label, "카페" in title, title)
            close_sheet(page)

        expect("아이폰 콘솔 오류 없음", not err_ip, err_ip[:3])
        expect("안드로이드 콘솔 오류 없음", not err_an, err_an[:3])
        ctx_ip.close()
        ctx_an.close()
        b.close()

        # ---------- 2부: 삼성 인터넷 UA ----------
        #   소프트웨어 렌더(swiftshader)는 웹뷰를 세 개 띄우면 셰이더 프로그램을
        #   만들지 못해 콘솔에 오류를 뱉는다(앱 문제가 아니라 이 환경의 한계).
        #   삼성 인터넷은 브라우저를 새로 띄워 두 화면만으로 확인한다.
        print("\n== 7) 삼성 인터넷 UA 에서도 같은지")
        b2 = p.chromium.launch(executable_path=CHROME,
                               args=["--use-gl=angle", "--use-angle=swiftshader",
                                     "--enable-unsafe-swiftshader"])
        ctx_ss = b2.new_context(**SAMSUNG)
        ctx_p2 = b2.new_context(**ANDROID)
        name_ss = "터치삼성" + STAMP
        name_p2 = "터치짝" + STAMP
        ss, err_ss = enter(ctx_ss, name_ss, "삼성인터넷")
        p2, err_p2 = enter(ctx_p2, name_p2, "안드로이드(짝)")
        walk_to(p2, 2.6, -16.0, -0.2)
        walk_to(ss, 1.6, -18.0, 3.0)
        expect("삼성 인터넷 화면에 파트너 있음", have_partner(ss, name_p2))
        st, pos = cheer_tap(ss, name_p2, jitter=8.0)
        expect("삼성 인터넷 흔들림 8px 탭에서 응원 시트 열림", is_cheer_sheet(st),
               {"pos": pos, "sheet": st})
        close_sheet(ss)
        expect("삼성 인터넷 콘솔 오류 없음", not err_ss, err_ss[:3])
        expect("삼성 인터넷 짝 콘솔 오류 없음", not err_p2, err_p2[:3])
        ctx_ss.close()
        ctx_p2.close()
        b2.close()

    print("\n결과: %s" % ("모두 통과" if not FAIL else "실패 %d개" % len(FAIL)))
    if FAIL:
        for f in FAIL:
            print("  ✗ " + f)
        sys.exit(1)


run()
