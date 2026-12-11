"""운영 사이트가 아이폰 크기에서 정상으로 뜨는지만 본다 (입장은 하지 않는다 —
   운영 DB 에 시험용 캐릭터를 만들지 않기 위해)."""
import sys
from playwright.sync_api import sync_playwright
CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
URL = "https://wezest-3d.onrender.com/"
IPHONE = {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 3,
          "is_mobile": True, "has_touch": True,
          "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"}
FPS = """async (ms) => await new Promise(r => { let n=0,t0=0;
  function tick(t){ if(!n)t0=t; n++;
    if(t-t0<ms) requestAnimationFrame(tick); else r({frames:n, fps:(n-1)/((t-t0)/1000)}); }
  requestAnimationFrame(tick); })"""
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"])
    ctx = b.new_context(**IPHONE); page = ctx.new_page()
    errs = []; page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(URL, wait_until="load", timeout=90000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true", timeout=60000)
    info = page.evaluate("""() => { const r = window.__w3d.renderer;
      return {pixelRatio: r.getPixelRatio(), canvas: r.domElement.width+'x'+r.domElement.height,
              shadows: r.shadowMap.enabled, calls: r.info.render.calls}; }""")
    fps = page.evaluate(FPS, 8000)
    blurs = page.evaluate("""() => [...document.querySelectorAll('*')].filter(e =>
      { const s = getComputedStyle(e); return (s.backdropFilter && s.backdropFilter !== 'none')
        || (s.webkitBackdropFilter && s.webkitBackdropFilter !== 'none'); }).length""")
    print("render:", info)
    print("fps: %.2f (%d frames)" % (fps["fps"], fps["frames"]))
    print("backdrop-filter 쓰는 요소:", blurs)
    print("pageerrors:", errs)
    page.screenshot(path="bench/results/prod_entry.png", animations="disabled", timeout=60000)
    print("screenshot saved")
    ctx.close(); b.close()
