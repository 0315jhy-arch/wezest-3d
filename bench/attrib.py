"""어떤 요소가 프레임을 잡아먹는지 재본다 — 같은 화면에서 설정만 바꿔 가며 fps 비교.

bench/attrib.sh 가 서버를 띄운 뒤 이 파일을 돌린다.

주의: 이 환경은 GPU 가 없어 소프트웨어 렌더(SwiftShader)로 그린다.  절대 fps 는
아이폰과 다르지만, 픽셀 수·그림자·합성 비용이 프레임에 미치는 **비율**은 그대로
드러난다.
"""
import json
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5057"
SECS = float(sys.argv[2]) if len(sys.argv) > 2 else 6.0
OUT = sys.argv[3] if len(sys.argv) > 3 else "bench/results/attrib.json"

IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 3,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}

MEASURE = """
async (ms) => {
  return await new Promise(resolve => {
    let n = 0, t0 = 0;
    function tick(t) {
      if (!n) t0 = t;
      n++;
      if (t - t0 < ms) requestAnimationFrame(tick);
      else resolve({frames: n, fps: (n - 1) / ((t - t0) / 1000),
                    avg_ms: (t - t0) / (n - 1)});
    }
    requestAnimationFrame(tick);
  });
}
"""

CONFIGS = [
    ("그대로", "() => {}"),
    ("그림자 끔", "() => { window.__w3d.renderer.shadowMap.enabled=false;"
                 " document.querySelectorAll('canvas').length; }"),
    ("pixelRatio 1.5", "() => { const r=window.__w3d.renderer;"
                       " r.setPixelRatio(1.5); r.setSize(innerWidth,innerHeight); }"),
    ("backdrop-filter 끔", "() => { const s=document.createElement('style');"
                          " s.textContent='*{backdrop-filter:none !important;"
                          "-webkit-backdrop-filter:none !important}';"
                          " document.head.appendChild(s); }"),
]


def main():
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist",
        ])
        ctx = browser.new_context(**IPHONE)
        page = ctx.new_page()
        page.goto(BASE, wait_until="load", timeout=60000)
        page.wait_for_function("() => (window.__w3d && window.__w3d.ready) === true", timeout=40000)
        page.fill("#nameInput", "측정이")
        page.click("#enterBtn")
        page.wait_for_timeout(6000)
        for label, js in CONFIGS:
            page.evaluate(js)
            page.wait_for_timeout(1200)
            m = page.evaluate(MEASURE, int(SECS * 1000))
            m["label"] = label
            results.append(m)
            print("%-22s fps=%5.2f  frame=%6.1fms  frames=%d"
                  % (label, m["fps"], m["avg_ms"], m["frames"]))
        ctx.close()
        browser.close()
    with open(OUT, "w") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
