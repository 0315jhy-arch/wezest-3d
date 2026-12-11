"""실시간 접속자 수·이동/응원 반영 속도·자전거 높이를 실제 화면으로 확인한다.

확인하는 것
  1. `🟢 N명 접속 중` 배지 — 한 명이면 1, 둘이면 2, 한 명이 나가면 바로 1 (두 화면)
  2. 배지를 누르면 접속자 이름 목록이 열리는지
  3. 내가 움직인 것이 서버에 닿기까지, 다른 사람이 움직인 것이 내 화면에 닿기까지
     걸리는 시간 (각각 1초 이내)
  4. 응원을 보낸 것이 내 화면에 도착하기까지 걸리는 시간 (1초 이내)
  5. 자전거(25센트 라이드)에 앉은 사람이 다른 사람 화면에서 땅에 박히지 않고 안장
     높이(y≈1.96)에 앉아 보이는지 — 스크린샷
  6. 자전거에서 내리면 곧바로 바닥(y=0)으로 내려와 공중에 뜨지 않는지 — 스크린샷

속도는 **한 화면만 띄워** 잰다. 한 브라우저에 3D 화면 두 개를 동시에 돌리면 소프트웨어
렌더링이 CPU 를 다 먹고, 뒤에 있는 탭은 브라우저가 타이머를 1초 단위로 늦춰서 값이
실제보다 몇 배로 나왔다(처음에 그렇게 재서 3~14초가 나왔다). 그래서 상대는 API 로
움직여 두고, 내 화면이 그걸 얼마 만에 받는지만 잰다.

실행: sh bench/realtime.sh
"""
import os
import sys
import time

import requests
from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5064"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
STAMP = str(int(time.time()))[-4:]
A_NAME = "실시간" + STAMP
B_NAME = "동기화" + STAMP
ME_NAME = "사진" + STAMP
FRIEND = "친구" + STAMP
WATCH = "지켜봄" + STAMP
FAIL = []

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


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


def enter(browser, name, dev, tag):
    ctx = browser.new_context(**dev)
    ctx.add_init_script("""
      Object.defineProperty(document,'hidden',{get:()=>false});
      Object.defineProperty(document,'visibilityState',{get:()=>'visible'});
    """)
    page = ctx.new_page()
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
    page.wait_for_function("() => !window.__w3d.players.intro()", timeout=25000)
    print("%s 입장 완료 (%s)" % (tag, name))
    return ctx, page, errs


def badge(page):
    return page.evaluate("""() => {
      const b=document.getElementById('onlineBadge');
      return {shown:b.classList.contains('show'),
              text:document.getElementById('onlineText').textContent.trim(),
              n:window.__w3d.online().n, names:window.__w3d.online().names};}""")


def wait_until(fn, timeout=4.0, step=0.02):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if fn():
                return time.time() - t0
        except Exception:
            pass
        time.sleep(step)
    return None


def post_presence(name, x, z, y=0, sitting=False, bike=False, ry=0, leave=False):
    body = {"name": name, "x": x, "z": z, "y": y, "ry": ry,
            "sitting": sitting, "bike": bike}
    if leave:
        body["leave"] = True
    r = requests.post(BASE + "/api/presence", json=body, timeout=10)
    r.raise_for_status()
    return r.json()


# ---------------------------------------------------------------- 두 사람 접속자 수
def two_people(browser):
    ca, a, ea = enter(browser, A_NAME, IPHONE, "A")
    time.sleep(1.0)
    b0 = badge(a)
    expect("배지 표시(혼자=1명)", b0["shown"] and b0["n"] == 1 and "1명" in b0["text"], b0)

    cb, b, eb = enter(browser, B_NAME, ANDROID, "B")
    dt = wait_until(lambda: badge(a)["n"] == 2, 4.0)
    expect("B 입장 → A 화면 2명 (%.2fs)" % (dt if dt is not None else -1),
           dt is not None and dt < 1.5, badge(a))
    expect("배지 이름 목록", set(badge(a)["names"]) == {A_NAME, B_NAME},
           badge(a)["names"])

    a.bring_to_front()
    c = a.evaluate("""() => { const b=document.getElementById('onlineBadge');
      const r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}; }""")
    opened = False
    for how in ("tap", "mouse", "js"):        # 실제 탭 → 마우스 → 스크립트 순
        if how == "tap":
            a.touchscreen.tap(c["x"], c["y"])
        elif how == "mouse":
            a.mouse.click(c["x"], c["y"])
        else:
            a.evaluate("() => document.getElementById('onlineBadge').click()")
        a.wait_for_timeout(450)
        opened = a.evaluate(
            "() => document.getElementById('sheetScrim').classList.contains('open')")
        if opened:
            break
    txt = a.inner_text("#sheetBody")
    expect("배지 누르면 이름 목록", A_NAME in txt and B_NAME in txt, txt[:120])
    a.evaluate("() => window.__w3d.zone.close()")
    a.wait_for_timeout(150)

    b.goto("about:blank")      # 다른 화면으로 떠나는 것과 같다(pagehide → leave 비콘)
    dt = wait_until(lambda: badge(a)["n"] == 1, 12.0, 0.05)
    expect("B 퇴장 → A 화면 1명 (%.2fs)" % (dt if dt is not None else -1),
           dt is not None, badge(a))
    return ca, ea, cb, eb


# ------------------------------------------------------------ 한 화면 (속도·높이)
def single_room(browser):
    ctx, page, errs = enter(browser, ME_NAME, IPHONE, "한 화면")
    seats = page.evaluate("() => window.__w3d.seat.list()")
    bikes = [s for s in seats if s["bike"]]
    expect("자전거 자리 3곳", len(bikes) == 3, len(bikes))
    seat = bikes[1]
    # 속도를 재는 동안은 그리기를 쉬게 한다 — 소프트웨어 렌더링이 타이머를 굶겨
    # 0.5초 신호가 3초까지 밀린다(실제 폰에서는 그리기가 GPU 라 이렇게 안 밀린다).
    page.evaluate("() => { window.__w3d.players.paint(false); window.__w3d.players.stop(); }")

    # (1) 내 이동 → 서버
    def server_has(x, z):
        d = post_presence(WATCH, 0, 0)
        me = [o for o in d.get("others", []) if o["name"] == ME_NAME]
        return bool(me) and abs(me[0]["x"] - x) < 0.15 and abs(me[0]["z"] - z) < 0.15

    page.evaluate("() => window.__w3d.players.tp(9.5, 12.5)")
    t0 = time.time()
    got = None
    while time.time() - t0 < 6:
        if server_has(9.5, 12.5):
            got = time.time() - t0
            break
        time.sleep(0.02)
    expect("내 이동 → 서버 반영 (%.2fs)" % (got if got is not None else -1),
           got is not None and got < 1.0)

    # (2) 다른 사람 이동 → 내 화면
    fx, fz = 6.0, 8.0
    post_presence(FRIEND, fx, fz)
    ok = wait_until(lambda: (lambda r: bool(r) and abs(r["x"] - fx) < 0.2
                             and abs(r["z"] - fz) < 0.2)(page.evaluate(
                                 "() => window.__w3d.players.remote('%s')" % FRIEND)), 4.0)
    expect("다른 사람 표시", ok is not None, page.evaluate(
        "() => window.__w3d.players.remote('%s')" % FRIEND))
    fx += 4.0
    t0 = time.time()
    post_presence(FRIEND, fx, fz)
    got = wait_until(lambda: (lambda r: bool(r) and abs(r["x"] - fx) < 0.4)(page.evaluate(
        "() => window.__w3d.players.remote('%s')" % FRIEND)), 3.0, 0.02)
    expect("다른 사람 이동 → 내 화면 (%.2fs)" % (got if got is not None else -1),
           got is not None and got < 1.0,
           page.evaluate("() => window.__w3d.players.remote('%s')" % FRIEND))

    # (3) 응원 → 내 화면
    page.evaluate("""() => {
      window.__cheers=[];
      const el=document.getElementById('toast');
      new MutationObserver(()=>{if(el.textContent.indexOf('응원을 받았습니다')>=0)
         window.__cheers.push(Date.now());}).observe(el,{childList:true,subtree:true,characterData:true});
    }""")
    t0 = time.time()
    requests.post(BASE + "/api/cheer_msg",
                  json={"name": FRIEND, "to": ME_NAME}, timeout=10).raise_for_status()
    got = None
    for _ in range(100):
        v = page.evaluate("() => (window.__cheers||[])[0]||null")
        if v:
            got = v / 1000.0 - t0
            break
        time.sleep(0.02)
    expect("응원 → 내 화면 (%.2fs)" % (got if got is not None else -1),
           got is not None and got < 1.0,
           page.evaluate("() => document.getElementById('toast').textContent"))

    # (4) 내가 자전거에 앉으면 내 높이 / 내리면 바닥
    page.evaluate("(i) => window.__w3d.seat.sit(i)", seat["i"])
    page.wait_for_timeout(150)
    mine = page.evaluate("() => window.__w3d.players.mine()")
    expect("내 화면: 안장 높이에 앉음 (y=%.2f)" % mine["y"],
           mine["sitting"] and mine["bike"] and mine["y"] > 1.6, mine)
    page.evaluate("() => window.__w3d.seat.stand()")
    page.wait_for_timeout(120)
    mine = page.evaluate("() => window.__w3d.players.mine()")
    expect("내 화면: 내리면 바로 y=0 (y=%.3f)" % mine["y"],
           abs(mine["y"]) < 0.001 and not mine["sitting"], mine)

    # (5) 다른 사람이 자전거에 앉은 모습 / 내린 모습 — 스크린샷
    page.evaluate("() => { window.__w3d.players.paint(true); window.__w3d.players.start(); }")
    # 옆에서 본 모습 — 바닥·자전거·사람이 한 화면에 들어오게
    page.evaluate("(p) => window.__w3d.players.tp(p.x, p.z)",
                  {"x": seat["x"] + 8.0, "z": seat["z"]})
    page.evaluate("() => window.__w3d.players.setCam(1.5708, 0.28, 5.5)")
    page.evaluate("() => window.__w3d.players.hideMe(true)")
    post_presence(WATCH, 40, 40, leave=True)      # 지켜보던 사람은 화면에서 뺀다
    post_presence(FRIEND, seat["x"], seat["z"], y=seat["y"] - 0.2,
                  sitting=True, bike=True, ry=seat["ry"])
    ok = wait_until(lambda: (lambda r: bool(r) and abs(r["y"] - (seat["y"] - 0.2)) < 0.12
                             and r["bike"])(page.evaluate(
                                 "() => window.__w3d.players.remote('%s')" % FRIEND)), 6.0, 0.05)
    r = page.evaluate("() => window.__w3d.players.remote('%s')" % FRIEND)
    expect("화면: 앉은 사람이 안장 높이(y=%.2f)" % (r["y"] if r else -1), ok is not None, r)
    page.wait_for_timeout(1300)
    p1 = os.path.join(OUT, "realtime_bike_other.png")
    page.screenshot(path=p1)
    print("     스크린샷(앉음): %s" % p1)

    post_presence(FRIEND, seat["x"] + 0.3, seat["z"] - 1.9)
    ok = wait_until(lambda: (lambda r: bool(r) and abs(r["y"]) < 0.3
                             and not r["bike"])(page.evaluate(
                                 "() => window.__w3d.players.remote('%s')" % FRIEND)), 8.0, 0.05)
    r = page.evaluate("() => window.__w3d.players.remote('%s')" % FRIEND)
    expect("화면: 내린 사람이 바닥(y=%.2f)" % (r["y"] if r else -1),
           ok is not None and abs(r["y"]) < 0.3, r)
    page.wait_for_timeout(1300)
    p2 = os.path.join(OUT, "realtime_bike_other_stand.png")
    page.screenshot(path=p2)
    print("     스크린샷(내림): %s" % p2)

    page.evaluate("() => window.__w3d.players.hideMe(false)")
    ctx.close()
    return errs


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME,
                                     args=["--no-sandbox",
                                           "--disable-background-timer-throttling",
                                           "--disable-renderer-backgrounding",
                                           "--disable-backgrounding-occluded-windows"])
        ca, ea, cb, eb = two_people(browser)
        for c in (ca, cb):        # 사진은 한 사람만 띄워 찍는다 (뒤 탭은 다시 그리지 않는다)
            try:
                c.close()
            except Exception:
                pass
        time.sleep(1.0)
        print("")
        print("[2] 한 화면에서 반응 속도·자전거 높이")
        ep = single_room(browser)
        expect("콘솔 오류 0건", not (ea + eb + ep), (ea + eb + ep)[:3])
        browser.close()
    print("")
    if FAIL:
        print("실패 %d개: %s" % (len(FAIL), ", ".join(FAIL)))
        sys.exit(1)
    print("전부 통과")


main()
