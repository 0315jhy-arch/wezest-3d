"""운영(Render) 확인 — 화면 로딩·콘솔 오류 0건·AI 세부질문 답변.

이름을 넣어 입장하지 않는다(운영 DB 에 프로필을 남기지 않으려고).
"""
import json
import sys
import urllib.request

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = "https://wezest-3d.onrender.com"
IPHONE = {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 3,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}
FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  " + str(extra)[:300]))
    if not cond:
        FAIL.append(label)


def ask(q):
    req = urllib.request.Request(BASE + "/api/ask",
                                 data=json.dumps({"question": q}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


print("== 1) 운영 AI 상담 — 유산균·치약")
a1 = ask("유산균 몇살아이부터먹여도되나요?")
a2 = ask("암웨이 치약은 1세트에 몇개들어있나요?")
t1, t2 = a1.get("answer", ""), a2.get("answer", "")
print("  Q1:", t1.replace("\n", " | ")[:220])
print("  Q2:", t2.replace("\n", " | ")[:220])
expect("Q1 연령·어린이 안내", "연령" in t1 and "어린이" in t1, t1[:200])
expect("Q2 세트 개수 안내", "4개입" in t2 and "6개입" in t2, t2[:200])
expect("Q1 실시간 조회", a1.get("live") is True, a1.get("live"))

print("== 2) 운영 화면 로딩·콘솔")
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=[
        "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
    ctx = b.new_context(**IPHONE)
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    page.on("console", lambda m: errs.append("console:" + m.text)
            if m.type == "error" else None)
    page.goto(BASE + "/", wait_until="load", timeout=120000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true", timeout=120000)
    page.wait_for_timeout(4000)
    vp = page.evaluate("() => window.__w3d.viewport()")
    print("   ", vp)
    expect("캔버스가 화면 끝까지", vp["canvas"]["bottom"] >= vp["inner"][1] - 1, vp)
    expect("입장 화면 보임",
           page.evaluate("() => document.getElementById('startScrim').classList.contains('open')"))
    page.screenshot(path="bench/results/prod_start.png")
    expect("콘솔 오류 없음", not errs, errs[:3])
    ctx.close()
    b.close()

print("\n결과: %s" % ("모두 통과" if not FAIL else "실패 %d개" % len(FAIL)))
sys.exit(1 if FAIL else 0)
