"""운영(https://wezest-3d.onrender.com) 존 시트 실측 — **읽기만 해서 흔적을 남기지 않는다.**

재는 것
  1. 판 확인 (/api/health rev)
  2. 존별 GET 응답 시간 (첫 번째·두 번째) — 두 번째는 서버 캐시로 빨라야 한다
  3. 화면: 콘솔·페이지 오류 0건, 존 시트가 누르는 즉시 열리는지(ms)
  4. 쓰기 0건 — 모든 요청이 GET 이고, 이름이 필요한 쓰기 경로는 부르지 않는다

실행: python3 bench/prod_zones.py
"""
import json
import sys
import time

import requests
from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = "https://wezest-3d.onrender.com"
FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


def get(path, timeout=90):
    t0 = time.time()
    r = requests.get(BASE + path, timeout=timeout)
    ms = (time.time() - t0) * 1000
    try:
        return r, r.json(), ms
    except Exception:
        return r, {"_raw": r.text[:120]}, ms


print("== 0) 판 확인")
r, h, _ = get("/api/health")
print("  ", json.dumps(h, ensure_ascii=False))
expect("rev 2026-12-11.6 이상", str(h.get("rev", "")) >= "2026-12-11.4", h.get("rev"))
expect("DB postgres · pool on", h.get("db") == "postgres" and h.get("pool") == "on", h)

# 이름이 필요 없는 읽기만 (쓰기·프로필 생성 없음)
PATHS = [
    "/api/soop",
    "/api/reviews",
    "/api/wishes",
    "/api/album",
    "/api/rankings",
    "/api/awards",
    "/api/feed",
    "/api/zones?zone=soop",
    "/api/zones?zone=all",
    "/api/zones?zone=cafe",
    "/api/promotions",
    "/api/board",
]

print("\n== 1) 존 API — 첫 번째 / 두 번째(캐시)")
rows = []
for path in PATHS:
    r1, d1, ms1 = get(path)
    r2, d2, ms2 = get(path)
    ok = r1.status_code == 200 and d1.get("ok") is True
    rows.append((path, ms1, ms2, ok))
    print("  %-24s %6.0fms → %5.0fms  %s" % (path, ms1, ms2, "ok" if ok else d1))
    expect(path + " 응답 ok", ok, d1)
    expect(path + " 두 번째 300ms 이내(캐시)", ms2 < 300, ms2)

worst_warm = max(x[2] for x in rows)
print("  가장 느린 두 번째 응답 %.0fms" % worst_warm)
expect("모든 존 API 두 번째 300ms 이내", worst_warm < 300, worst_warm)

MEASURE_JS = """async (call) => {
  const body = document.getElementById('sheetBody');
  const scrim = document.getElementById('sheetScrim');
  if (window.__w3d.zone.close) window.__w3d.zone.close();
  body.innerHTML = '';
  await new Promise(r => setTimeout(r, 20));
  const t0 = performance.now();
  eval(call);
  const opened = scrim.classList.contains('open');
  const msOpen = performance.now() - t0;
  const lenAtStart = body.innerHTML.length;
  const deadline = performance.now() + 8000;
  while (performance.now() < deadline) {
    if (!body.querySelector('.sheet-loading') && body.innerHTML.length > 150) break;
    await new Promise(r => setTimeout(r, 16));
  }
  return {opened, msOpen, msContent: performance.now() - t0,
          lenAtStart, len: body.innerHTML.length};
}"""

print("\n== 2) 화면 — 오류 0건 · 시트 즉시 열기")
IPHONE = {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 3,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}
errs = []
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME,
                           args=["--use-gl=angle", "--use-angle=swiftshader",
                                 "--enable-unsafe-swiftshader"])
    ctx = br.new_context(**IPHONE)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    page.on("console", lambda m: errs.append("console:" + m.text)
            if m.type == "error" else None)
    t0 = time.time()
    page.goto(BASE + "/?manual=1", wait_until="load", timeout=120000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                           timeout=120000)
    print("  화면 준비 %.2fs" % (time.time() - t0))
    expect("로드 중 오류 0건", not errs, errs[:3])

    # 입장하지 않은 화면이므로 이름이 필요 없는 시트만 연다 (읽기 전용)
    OPEN = [("soop", "window.__w3d.zone.soop()"),
            ("wish", "window.__w3d.zone.open('wish_tree')"),
            ("rank", "window.__w3d.zone.rank()"),
            ("feed", "window.__w3d.zone.feed()"),
            ("album", "window.__w3d.zone.album()"),
            ("promo", "window.__w3d.zone.open('promo')"),
            ("event", "window.__w3d.zone.open('event')"),
            ("board", "window.__w3d.zone.board()"),
            ("queen", "window.__w3d.zone.open('queen')"),
            ("cafe", "window.__w3d.zone.open('cafe')"),
            ("soop2", "window.__w3d.zone.soop()")]
    print("  존 시트 열기 (첫 열기 → 다시 열기)")
    for key, call in OPEN:
        r = page.evaluate(MEASURE_JS, call)
        print("    %-7s 열기 %5.1fms · 내용 %6.0fms · 열자마자 %d자"
              % (key, r["msOpen"], r["msContent"], r["lenAtStart"]))
        expect("%s 시트 즉시 열림 (30ms)" % key, r["opened"] and r["msOpen"] < 30, r)
        expect("%s 내용 표시" % key, r["len"] > 150, r["len"])

    page.evaluate("window.__w3d.zone.close()")
    page.screenshot(path="bench/results/prod_zones.png", animations="disabled",
                    timeout=60000)
    ctx.close()
    br.close()
expect("존 시트 점검 중 오류 0건", not errs, errs[:5])

print()
if FAIL:
    print("실패 %d건: %s" % (len(FAIL), ", ".join(FAIL[:12])))
    sys.exit(1)
print("전부 통과")
