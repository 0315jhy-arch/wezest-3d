"""2026-12-15 9건 — 확인용 화면 캡처 도구.

카메라를 직접 놓고(프레임 루프를 잠시 멈춤) 캔버스만 JPEG 로 찍는다.
사용: python3 bench/shots_1215c.py <base_url> <view1,view2,...|all>
결과: bench/results/c_<view>.jpg
"""
import base64
import os
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5081"
WANT = (sys.argv[2] if len(sys.argv) > 2 else "all").split(",")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)

IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}

# 이름: (카메라 위치, 바라보는 점)
VIEWS = {
    # 좌표는 실제(공간 확대 ×1.485) 기준이다.
    "overview": ([0, 9.2, 34], [0, 1.2, -6]),
    "board_front": ([0, 5.6, 30], [0, 5.2, 0]),
    "board_diag": ([-24, 7.5, 22], [0, 5.0, 0]),
    "board_side": ([30, 6.0, 2], [0, 5.2, 0]),
    "board_back": ([0, 5.6, -30], [0, 5.2, 0]),
    "event_front": ([-11.1, 5.0, -2.0], [-11.1, 2.9, 13.9]),
    "event_back": ([-11.1, 4.2, 23.5], [-11.1, 2.8, 13.9]),
    "event_front2": ([-20.0, 4.6, 6.0], [-11.1, 2.8, 13.9]),
    "board_wide1": ([16.0, 9.0, -26.0], [0, 5.2, 0]),
    "board_wide2": ([26.0, 8.0, 22.0], [0, 5.0, 0]),
    "derma_zone": ([30, 4.6, -8], [45, 2.2, -19]),
    "derma_sign": ([33, 6.6, -12], [44.4, 5.6, -19.3]),
    "derma_easel": ([41.5, 2.6, -13.5], [46.3, 1.5, -17.2]),
    "derma_chair": ([42, 2.4, -21.5], [46.5, 1.5, -18.5]),
    "backwall": ([0, 5.6, -20], [0, 5.2, -33]),
    "eastwall": ([38, 6.2, -19], [49, 4.6, -19]),
}


def canvas_shot(page, name, cam, look):
    """프레임 루프를 멈추고 카메라를 놓은 뒤, 실제로 그려진 캔버스를 찍는다."""
    page.evaluate("""([c, l]) => {
      const b = window.__w3d;
      b.players.stop();
      b.camera.position.set(c[0], c[1], c[2]);
      b.camera.lookAt(l[0], l[1], l[2]);
      b.renderer.render(b.scene, b.camera);
    }""", [cam, look])
    page.wait_for_timeout(150)
    page.locator("#scene canvas").screenshot(path=os.path.join(OUT, "c_%s.png" % name),
                                             timeout=60000)
    page.evaluate("() => window.__w3d.players.start()")
    print("  saved c_%s.png" % name)


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--no-sandbox"])
        ctx = b.new_context(**IPHONE)
        page = ctx.new_page()
        page.on("pageerror", lambda e: print("PAGEERROR", e))
        page.goto(BASE + "/?shot=1&manual=1", wait_until="load", timeout=120000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                               timeout=120000)
        page.fill("#nameInput", "정하연")
        page.click("#enterBtn")
        page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
        page.wait_for_timeout(2000)
        page.evaluate("() => window.__w3d.players.hideMe(true)")
        page.evaluate("() => window.__w3d.players.setCam(2.9, .40, 12)")
        for name, (cam, look) in VIEWS.items():
            if WANT[0] != "all" and name not in WANT:
                continue
            canvas_shot(page, name, cam, look)
        b.close()


if __name__ == "__main__":
    main()
