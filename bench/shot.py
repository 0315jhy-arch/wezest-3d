"""화면이 제대로 그려지는지 확인용 스크린샷을 남긴다.

· 3D 캔버스: render 직후 같은 태스크에서 toDataURL (preserveDrawingBuffer=false 라도 찍힌다)
· 화면 전체: playwright screenshot (소프트웨어 렌더라 느려서 실패하면 건너뜀)
"""
import base64
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5057"
LABEL = sys.argv[2] if len(sys.argv) > 2 else "shot"

IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 3,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}

CAPTURE = """() => {
  const b = window.__w3d;
  b.renderer.render(b.scene, b.camera);
  return b.renderer.domElement.toDataURL("image/jpeg", .8);
}"""

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME, args=[
        "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    ctx = browser.new_context(**IPHONE)
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(BASE, wait_until="load", timeout=60000)
    page.wait_for_function("() => (window.__w3d && window.__w3d.ready) === true", timeout=40000)
    page.fill("#nameInput", "그림이")
    page.click("#enterBtn")
    page.wait_for_timeout(9000)

    # 3D 장면(캔버스)만
    url = page.evaluate(CAPTURE)
    if url and len(url) > 5000:
        data = base64.b64decode(url.split(",")[1])
        open("bench/results/%s_canvas.jpg" % LABEL, "wb").write(data)
        print("canvas saved: bench/results/%s_canvas.jpg (%d bytes)" % (LABEL, len(data)))
    else:
        print("canvas capture EMPTY (len=%d) — 사진찍기(preserveDrawingBuffer=false) 문제"
              % len(url or ""))

    # 화면 전체 (HUD 포함)
    try:
        page.screenshot(path="bench/results/%s_screen.png" % LABEL,
                        animations="disabled", timeout=60000)
        print("screen saved: bench/results/%s_screen.png" % LABEL)
    except Exception as exc:
        print("screen skipped: %s" % exc)
    print("pageerrors:", errs)
    ctx.close()
    browser.close()
