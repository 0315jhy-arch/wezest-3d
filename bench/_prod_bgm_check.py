"""운영(Render)에서 새 판이 뜨고 입장 화면에서 BGM 소리가 만들어지는지 확인.
   이름을 넣어 입장하지는 않는다(팀 보드에 점검이 이름이 남지 않게)."""
import json
from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = "https://wezest-3d.onrender.com"
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=[
        "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3,
                      is_mobile=True, has_touch=True,
                      user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                                  "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                                  "Mobile/15E148 Safari/604.1"))
    pg = c.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/", wait_until="domcontentloaded", timeout=90000)
    pg.wait_for_function("() => (window.__w3d && window.__w3d.ready) === true", timeout=90000)
    pg.wait_for_timeout(3000)
    print("bgm:", json.dumps(pg.evaluate("() => window.__w3d.music.bgm()"), ensure_ascii=False))
    print("title:", pg.title())
    real = [e for e in errs if not any(k in e.lower() for k in
            ("youtube", "ytimg", "compute-pressure", "permissions policy"))]
    print("errors:", real[:5])
    pg.screenshot(path="bench/results/prod_entry.png")
    b.close()
