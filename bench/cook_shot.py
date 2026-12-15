"""퀸쿡 요리 자세를 게임 카메라(플레이어를 도는 카메라)로 찍는다.

앞선 시도에서 renderer.render 를 직접 부르는 방식은 이 환경(소프트웨어 GL)에서
화면이 바뀌지 않아, 게임이 매 프레임 쓰는 카메라(setCam: yaw/pitch/dist)로 찍는다.
"""
import os
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5084"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True}

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=[
        "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--no-sandbox"])
    page = b.new_context(**IPHONE).new_page()
    page.on("pageerror", lambda e: print("PAGEERROR", e))
    page.goto(BASE + "/?manual=1", wait_until="load", timeout=120000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true", timeout=120000)
    page.fill("#nameInput", "정하연")
    page.click("#enterBtn")
    page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
    page.wait_for_timeout(1500)
    q = [s for s in page.evaluate("() => window.__w3d.seat.list()") if s["zone"] == "퀸쿡존"]
    page.evaluate("(i) => window.__w3d.seat.sit(i)", q[0]["i"])
    page.wait_for_timeout(2600)
    print("seat", q[0])
    print("head", page.evaluate("() => window.__w3d.fix9.cookHead()"))
    # 카메라: 플레이어를 중심으로 도는 게임 카메라 (yaw 0 = 남쪽에서 봄)
    for name, (yaw, pitch, dist) in [
        ("q1", (1.75, .30, 5.2)),
        ("q2", (1.45, .22, 6.0)),
        ("q3", (2.10, .34, 5.6)),
        ("q4", (1.60, .45, 7.4)),
    ]:
        page.evaluate("([y, p, d]) => window.__w3d.players.setCam(y, p, d)", [yaw, pitch, dist])
        page.wait_for_timeout(5000)
        cam = page.evaluate("""() => {const c = window.__w3d.camera;
          return {p: c.position.toArray().map(n => +n.toFixed(2)),
                  cam: window.__w3d.players.cam()};}""")
        page.screenshot(path=os.path.join(OUT, "q_%s.png" % name), timeout=60000)
        print("saved q_%s" % name, yaw, pitch, dist, cam)
    b.close()
