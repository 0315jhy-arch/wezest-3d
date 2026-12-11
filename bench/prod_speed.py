"""운영(https://wezest-3d.onrender.com) 속도·정합 실측 — 흔적을 남기지 않는다.

재는 것
  1. "/" TTFB (따뜻한 상태)
  2. /api/session 왕복 1번 기준 시간 (모르는 토큰 → found=false, DB 문장 1개)
  3. /api/check 응답 시간 — **dry** 로 보내 화면·DB 에 아무것도 남기지 않고
     같은 문장을 실제로 실행해 본다 (넣기·빼기 두 방향 모두)
  4. dry 뒤 /api/board 가 그대로인지 (되돌림 확인 — 운영 DB 에 흔적 0)
  5. 실제 화면 로드: 콘솔·페이지 오류 0건, 첫 화면까지 걸린 시간

실행: python3 bench/prod_speed.py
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


def timed(method, path, **kw):
    t0 = time.time()
    r = requests.request(method, BASE + path, timeout=90, **kw)
    ms = (time.time() - t0) * 1000
    try:
        data = r.json()
    except Exception:
        data = {"_raw": r.text[:200]}
    print("  %-6s %-24s %3d %7.0fms %s" % (method, path, r.status_code, ms,
                                           json.dumps(data, ensure_ascii=False)[:130]))
    return r, data, ms


print("== 1) 기본 응답 시간")
root = []
for _ in range(3):
    t0 = time.time()
    r = requests.get(BASE + "/", timeout=90)
    root.append((time.time() - t0) * 1000)
print("  GET /  %s ms" % ", ".join("%.0f" % v for v in root))
expect("첫 화면 TTFB 1초 이내 (따뜻한 상태)", min(root) < 1000, root)

r, d, ms_session = timed("GET", "/api/session?token=" + "probe" * 9)
expect("모르는 토큰 → found=false", d.get("found") is False, d)
print("  · /api/session 1왕복 ≈ %.0fms" % ms_session)

print("== 2) /api/check (dry — 되돌리는 점검)")
r, b, _ = timed("GET", "/api/board")
status = b.get("board", {}).get("today_status") or []
target = next((x for x in status if x.get("item_ids")), None)
expect("전광판에 도장 있는 참가자 있음", target is not None, status[:2])
if not target:
    print("  (도장이 있는 참가자가 없어 /api/check 실측을 건너뜁니다)")
    target = None
else:
    name, item = target["name"], target["item_ids"][0]
    before = sorted(target["item_ids"])
    print("  · 참가자 %s / 항목 %s · 현재 %d개" % (name, item, len(before)))

    r, on, ms_on = timed("POST", "/api/check",
                         json={"name": name, "item": item, "checked": True, "dry": True})
    expect("dry 넣기 fast=true", on.get("fast") is True and on.get("ok") is True, on)
    expect("dry 넣기 시간 1초 미만", ms_on < 1000, ms_on)

    r, off, ms_off = timed("POST", "/api/check",
                           json={"name": name, "item": item, "checked": False, "dry": True})
    expect("dry 빼기 fast=true", off.get("fast") is True and off.get("ok") is True, off)
    expect("dry 빼기 시간 1초 미만", ms_off < 1000, ms_off)
    expect("dry 빼기 결과 코인 −1", off.get("earned") == -1, off.get("earned"))

    r, b2, _ = timed("GET", "/api/board")
    after = sorted(next((x["item_ids"] for x in b2["board"]["today_status"]
                         if x["name"] == name), []))
    expect("dry 뒤 운영 DB 그대로", before == after, {"before": before, "after": after})

print("== 3) 화면 로드 (아이폰 크기·입장하지 않음)")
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
    page.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    t0 = time.time()
    page.goto(BASE + "/", wait_until="load", timeout=120000)
    load = time.time() - t0
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true", timeout=120000)
    ready = time.time() - t0
    print("  load %.2fs · 3D ready %.2fs" % (load, ready))
    expect("3D 준비 8초 이내", ready < 8, ready)
    page.screenshot(path="bench/results/prod_speed.png", animations="disabled", timeout=60000)
    ctx.close()
    br.close()
expect("콘솔·페이지 오류 0건", not errs, errs[:3])

print()
if FAIL:
    print("실패 %d건: %s" % (len(FAIL), ", ".join(FAIL)))
    sys.exit(1)
print("전부 통과")
