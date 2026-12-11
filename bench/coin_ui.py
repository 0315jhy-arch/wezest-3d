"""약속 같이하기 코인이 화면에서도 +1 / -1 로 맞는지 (코인 배지까지) 확인."""
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1]
IPHONE = {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True}
FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  " + str(extra)[:200]))
    if not cond:
        FAIL.append(label)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=[
        "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
    ctx = b.new_context(**IPHONE)
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true", timeout=90000)
    page.fill("#nameInput", "코인화면")
    page.click("#enterBtn")
    page.wait_for_function("() => !document.getElementById('startScrim').classList.contains('open')",
                           timeout=60000)
    page.wait_for_timeout(2000)

    page.evaluate("() => window.__w3d.zone.promise()")
    page.wait_for_timeout(700)
    page.fill("#pmTime", "오늘 밤 9시")
    page.fill("#pmTitle", "코인 점검 약속")
    page.click("#pmSubmit")
    page.wait_for_timeout(1200)
    before = page.evaluate("() => window.__w3d.players.coins()")
    page.click("#pmList [data-join]")
    page.wait_for_timeout(1200)
    after = page.evaluate("() => window.__w3d.players.coins()")
    badge = page.evaluate("() => document.querySelector('#stampPanel .count') "
                          ".textContent.trim()")
    expect("같이하기 +1", after == before + 1, (before, after))
    expect("코인 배지도 +1", ("%d" % (before + 1)) in badge, badge)
    page.screenshot(path="bench/results/d_join.png")
    page.click("#pmList [data-join]")
    page.wait_for_timeout(1200)
    back = page.evaluate("() => window.__w3d.players.coins()")
    expect("취소 -1", back == before, (before, back))
    toast = page.evaluate("() => document.getElementById('toast').textContent")
    print("    toast:", toast)
    expect("토스트에 -1 표시", "-1" in toast, toast)
    expect("콘솔 오류 없음", not errs, errs[:2])
    b.close()

print("\n결과: %s" % ("모두 통과" if not FAIL else "실패 %d개" % len(FAIL)))
sys.exit(1 if FAIL else 0)
