"""헤드리스 크로미움으로 3D 라운지를 아이폰 크기로 열어 렌더·네트워크를 잰다.

사용:
  python3 bench/measure.py [--url http://127.0.0.1:5057/] [--name 측정이] [--label before]

재는 것
  · 페이지 로드(fetch 완료) 시간, 첫 프레임까지
  · 입장 후 5초 동안의 초당 프레임(rAF 기준)
  · 캔버스 그리기 한 번(renderer.render)에 걸리는 시간
  · 각 API 응답 시간 (performance resource timing)
  · 콘솔 에러
"""
import argparse
import json
import statistics
import sys
import time

from playwright.sync_api import sync_playwright

IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 3,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"

FPS_JS = """
async (ms) => {
  return await new Promise(resolve => {
    const stamps = [];
    const t0 = performance.now();
    function tick(t) {
      stamps.push(t);
      if (t - t0 < ms) requestAnimationFrame(tick);
      else {
        const d = [];
        for (let i = 1; i < stamps.length; i++) d.push(stamps[i] - stamps[i-1]);
        const dur = (stamps[stamps.length-1] - stamps[0]) / 1000;
        d.sort((a,b)=>a-b);
        resolve({
          frames: stamps.length,
          fps: (stamps.length - 1) / dur,
          avg_ms: d.reduce((a,b)=>a+b,0)/d.length,
          p50_ms: d[Math.floor(d.length*0.5)],
          p95_ms: d[Math.floor(d.length*0.95)],
          worst_ms: d[d.length-1],
          over_33ms: d.filter(x=>x>33.4).length,
        });
      }
    }
    requestAnimationFrame(tick);
  });
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:5057/")
    ap.add_argument("--name", default="측정이")
    ap.add_argument("--label", default="run")
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    errors, logs = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=CHROME,
            args=[
                "--use-gl=angle", "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist",
                "--disable-gpu-sandbox",
            ],
        )
        ctx = browser.new_context(**IPHONE)
        page = ctx.new_page()
        page.on("console", lambda m: (logs.append((m.type, m.text)), errors.append(m.text))
                if m.type == "error" else logs.append((m.type, m.text)))
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))

        t0 = time.time()
        page.goto(args.url, wait_until="load", timeout=60000)
        load_ms = (time.time() - t0) * 1000
        try:
            page.wait_for_function("() => (window.__w3d && window.__w3d.ready) === true", timeout=30000)
            ready_ms = (time.time() - t0) * 1000
        except Exception:
            ready_ms = None

        # 입장
        page.fill("#nameInput", args.name)
        page.click("#enterBtn")
        page.wait_for_timeout(6000)   # 인트로 연출 + 첫 동기화

        fps = page.evaluate(FPS_JS, int(args.seconds * 1000))

        # 캔버스 draw 호출 비용 (renderer.render 한 번)
        draw = page.evaluate("""() => {
          const r = window.__w3d;
          if (!r) return null;
          const gl = r.renderer.getContext();
          const t = [];
          for (let i = 0; i < 60; i++) {
            const s = performance.now();
            r.renderer.render(r.scene, r.camera);
            gl.finish();
            t.push(performance.now() - s);
          }
          t.sort((a,b)=>a-b);
          return {p50: t[30], p95: t[57], avg: t.reduce((a,b)=>a+b,0)/t.length};
        }""")

        # 그리기 설정값
        info = page.evaluate("""() => {
          const r = window.__w3d;
          if (!r) return null;
          const c = r.renderer.domElement;
          return {
            pixelRatio: r.renderer.getPixelRatio(),
            drawCalls: r.renderer.info.render.calls,
            triangles: r.renderer.info.render.triangles,
            geometries: r.renderer.info.memory.geometries,
            textures: r.renderer.info.memory.textures,
            programs: r.renderer.info.programs ? r.renderer.info.programs.length : null,
            canvas: c.width + "x" + c.height,
            shadow: r.renderer.shadowMap.enabled,
          };
        }""")

        api = page.evaluate("""() => performance.getEntriesByType('resource')
          .filter(e => e.name.includes('/api/'))
          .map(e => ({path: new URL(e.name).pathname, ms: Math.round(e.duration),
                      size: e.transferSize}))""")

        try:
            page.screenshot(path="bench/results/shot_%s.png" % args.label,
                            full_page=False, animations="disabled", timeout=15000)
        except Exception as exc:
            print("screenshot skipped: %s" % exc, file=sys.stderr)
        ctx.close()
        browser.close()

    api_sorted = sorted(api, key=lambda a: -a["ms"])
    result = {
        "label": args.label,
        "url": args.url,
        "load_ms": round(load_ms),
        "ready_ms": round(ready_ms) if ready_ms else None,
        "fps": {k: round(v, 1) if isinstance(v, float) else v for k, v in fps.items()},
        "draw_ms": {k: round(v, 2) for k, v in draw.items()} if draw else None,
        "render": info,
        "api": api_sorted,
        "console_errors": errors[:20],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.out:
        with open(args.out, "w") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    sys.exit(main())
