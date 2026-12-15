"""운영(https://wezest-3d.onrender.com)에서 이번 4건이 실제로 도는지 읽기만 해서 확인한다.

사진첩에 시험 사진을 올리지 않는다(운영 DB 는 그대로 둔다) — 있는 사진만 본다.
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "https://wezest-3d.onrender.com"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--no-sandbox"])
        page = b.new_context(**IPHONE).new_page()
        page.on("pageerror", lambda e: print("PAGEERROR", e))
        page.goto(BASE + "/", wait_until="load", timeout=180000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                               timeout=180000)
        page.fill("#nameInput", "정하연")
        page.click("#enterBtn")
        page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=90000)
        page.wait_for_timeout(9000)          # 사진첩 게시판이 서버에서 사진을 받아 그릴 때까지
        page.evaluate("() => {const n = document.getElementById('pushSheet'); if (n) n.remove();}")
        print("easel     ", json.dumps(page.evaluate("() => window.__w3d.fix16.easel()"),
                                      ensure_ascii=False))
        print("queenFrame", json.dumps(page.evaluate("() => window.__w3d.fix16.queenFrame()"),
                                      ensure_ascii=False))
        print("album     ", json.dumps(page.evaluate("() => window.__w3d.fix16.album()"),
                                      ensure_ascii=False))
        print("albumCells", json.dumps(page.evaluate("() => window.__w3d.fix16.albumCells()"),
                                      ensure_ascii=False))
        print("jitter12  ", json.dumps(page.evaluate("() => window.__w3d.fix16.jitter(12)"),
                                      ensure_ascii=False))
        print("rev       ", page.evaluate("""async () => (await (await fetch('/api/health')).json()).rev"""))
        b.close()


main()
