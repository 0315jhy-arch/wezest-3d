"""2026-12-18 작업용 — 퀸쿡존 선반 '아래 칸'으로 내린 액자 3개를 여러 자리에서 본다.

카메라를 직접 놓고(프레임 루프를 잠시 멈춤) 캔버스만 찍는다.
사용: python3 bench/explore_1218.py <base_url> <view|all>
결과: bench/results/x18_<view>.png
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5097"
WANT = (sys.argv[2] if len(sys.argv) > 2 else "all").split(",")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)

IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}

VIEWS = {
    # 뒤쪽 조리대(아래 칸) 앞 — 플레이어가 걸어갈 수 있는 가장 가까운 자리(z≈29.6) 부근
    "walk_front": ([-25.5, 2.4, 29.9], [-25.5, 2.75, 32.4]),
    "walk_left": ([-28.4, 2.4, 29.8], [-25.5, 2.75, 32.4]),
    # 뒤쪽 조리대(아래 칸) 앞 — 섬과 벽 사이 통로에서
    "low_close": ([-25.5, 2.3, 28.6], [-25.5, 2.75, 32.4]),
    "low_mid": ([-25.5, 2.4, 26.5], [-25.5, 2.85, 32.4]),
    # 섬 너머 앞쪽(광장 쪽)에서
    "low_far": ([-25.5, 2.2, 19.0], [-25.5, 2.9, 32.4]),
    "low_front": ([-25.5, 1.9, 12.0], [-25.5, 3.0, 32.4]),
    "low_wide": ([-25.5, 2.2, 6.0], [-25.5, 3.4, 32.2]),
    # 살짝 옆에서 (겹침·기울기 확인)
    "low_side": ([-29.5, 2.4, 28.4], [-25.5, 2.8, 32.3]),
}


def canvas_shot(page, name, cam, look):
    page.evaluate("""([c, l]) => {
      const b = window.__w3d;
      b.players.stop();
      b.camera.position.set(c[0], c[1], c[2]);
      b.camera.lookAt(l[0], l[1], l[2]);
      b.renderer.render(b.scene, b.camera);
    }""", [cam, look])
    page.wait_for_timeout(200)
    p = os.path.join(OUT, "x18_%s.png" % name)
    page.locator("#scene canvas").screenshot(path=p, timeout=60000)
    page.evaluate("() => window.__w3d.players.start()")
    print("  saved x18_%s.png" % name)


def game_shot(page, name, px, pz, yaw, pitch, dist):
    """실제 플레이 카메라(플레이어를 도는 3인칭)로 찍는다."""
    page.evaluate("([x, z]) => window.__w3d.players.tp(x, z)", [px, pz])
    page.wait_for_timeout(250)
    page.evaluate("([y, p, d]) => window.__w3d.players.setCam(y, p, d)", [yaw, pitch, dist])
    page.wait_for_timeout(1600)
    p = os.path.join(OUT, "x18_%s.png" % name)
    page.locator("#scene canvas").screenshot(path=p, timeout=60000)
    print("  saved x18_%s.png" % name)


GAME_VIEWS = {
    "game_front": (-25.5, 29.4, 3.14159, .52, 9.5),
    "game_front_low": (-25.5, 29.6, 3.14159, .30, 9.5),
    "game_side": (-28.6, 29.5, 2.75, .40, 9.5),
    "game_seat": (-25.5, 23.25, 3.14159, .45, 9.5),
}


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--no-sandbox"])
        page = b.new_context(**IPHONE).new_page()
        page.on("pageerror", lambda e: print("PAGEERROR", e))
        page.goto(BASE + "/?shot=1&manual=1", wait_until="load", timeout=120000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                               timeout=120000)
        page.fill("#nameInput", "정하연")
        page.click("#enterBtn")
        page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
        page.wait_for_timeout(2400)
        page.evaluate("() => {const n = document.getElementById('pushSheet'); if (n) n.remove();}")
        page.evaluate("() => window.__w3d.players.hideMe(true)")
        print("shelf", json.dumps(page.evaluate("() => window.__w3d.fix17.shelf()"),
                                 ensure_ascii=False))
        for name, (cam, look) in VIEWS.items():
            if WANT[0] != "all" and name not in WANT:
                continue
            canvas_shot(page, name, cam, look)
        for name, args in GAME_VIEWS.items():
            if WANT[0] != "all" and name not in WANT:
                continue
            game_shot(page, name, *args)
        b.close()


if __name__ == "__main__":
    main()
