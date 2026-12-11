"""이번 요청 7가지 UI 점검 (아이폰 화면 에뮬레이션).

1) 화면 맨 아래 빈 띠 없음(캔버스가 뷰포트 끝까지)
2) 이름표·말풍선 텍스처가 고해상도(또렷)
3) 내 사업현황 — 목표 문구가 번갈아 뜨고 그 밑에 꿀팁이 같이 바뀜
4) 퀸쿡존에 앉으면 요리 모션(+다른 사람 화면에서도)
5) 일어나면 바로 원래 자세로 복귀
6) 옷장의 암웨이 뱃지(글씨 딱지 없음)
7) 콘솔 오류 0건

실행: sh bench/verify_ui.sh
"""
import base64
import sys
import time

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8071"
OUT = "bench/results"
FAIL = []


def expect(label, cond, extra=""):
    text = str(extra)
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  " + text[:300]))
    if not cond:
        FAIL.append(label)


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
  return b.renderer.domElement.toDataURL("image/jpeg", .85);
}"""


def canvas_shot(page, name):
    try:
        url = page.evaluate(CAPTURE)
        if url and len(url) > 5000:
            data = base64.b64decode(url.split(",")[1])
            open("%s/%s.jpg" % (OUT, name), "wb").write(data)
            print("    canvas → %s/%s.jpg" % (OUT, name))
    except Exception as exc:
        print("    canvas capture skip:", exc)


def enter(ctx, name, tag):
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    page.on("console", lambda m: errs.append("console:" + m.text)
            if m.type == "error" else None)
    page.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                           timeout=90000)
    page.fill("#nameInput", name)
    page.click("#enterBtn")
    page.wait_for_function(
        "() => !document.getElementById('startScrim').classList.contains('open')",
        timeout=60000)
    page.wait_for_timeout(1500)
    return page, errs


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME, args=[
        "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    ctx = browser.new_context(**IPHONE)
    page, errs = enter(ctx, "화면점검이", "a")

    print("== 1) 아이폰 화면 맨 아래 빈 띠")
    vp = page.evaluate("() => window.__w3d.viewport()")
    print("   ", vp)
    expect("캔버스가 #scene 을 꽉 채움",
           abs(vp["canvas"]["h"] - vp["scene"]["h"]) <= 1 and
           vp["canvas"]["top"] == vp["scene"]["top"], vp)
    expect("캔버스 아래끝 = 뷰포트 아래끝",
           vp["canvas"]["bottom"] >= vp["inner"][1] - 1, vp)
    expect("HUD 가 바닥에서 너무 떠 있지 않음",
           page.evaluate("""() => { const r = document.getElementById('hud')
             .getBoundingClientRect(); return Math.round(innerHeight - r.bottom); }""") <= 40)
    page.screenshot(path=OUT + "/a_bottom.png")

    print("== 2) 이름표·말풍선 글씨 또렷")
    me = page.evaluate("() => window.__w3d.players.mine()")
    print("    tag", me.get("tagTex"), "bubble", me.get("bubbleTex"))
    expect("이름표 텍스처 3배 해상도(960x252)",
           me.get("tagTex") and me["tagTex"][0] >= 960 and me["tagTex"][1] >= 252,
           me.get("tagTex"))
    expect("말풍선 텍스처 3배 해상도(1260x450)",
           me.get("bubbleTex") and me["bubbleTex"][0] >= 1260
           and me["bubbleTex"][1] >= 450, me.get("bubbleTex"))
    page.evaluate("() => window.__w3d.players.say('오늘도 함께 10코어!', 8)")
    page.wait_for_timeout(600)
    page.evaluate("() => window.__w3d.players.focus()")
    page.wait_for_timeout(500)
    canvas_shot(page, "a_name_bubble")

    print("== 3) 내 사업현황 목표 로테이션 + 꿀팁")
    page.evaluate("() => window.__w3d.zone.pv()")
    page.wait_for_timeout(600)
    read = """() => ({goal: document.getElementById('pvGoalText').textContent,
      tips: [...document.querySelectorAll('#pvGoalTips .nm')].map(e => e.textContent),
      list: [...document.querySelectorAll('#pvGoalList .nm')].map(e => e.textContent)})"""
    first = page.evaluate(read)
    print("    목표:", first["goal"])
    print("    꿀팁:", first["tips"])
    expect("목표 아래 꿀팁 3개", len(first["tips"]) == 3, first["tips"])
    page.screenshot(path=OUT + "/a_pv_sheet.png")
    page.wait_for_timeout(5600)
    second = page.evaluate(read)
    print("    다음:", second["goal"])
    expect("목표가 번갈아 바뀜", second["goal"] != first["goal"],
           (first["goal"], second["goal"]))
    expect("꿀팁도 같이 바뀜", second["tips"] != first["tips"], second["tips"])
    page.evaluate("() => window.__w3d.zone.close()")
    page.wait_for_timeout(400)

    print("== 4) 퀸쿡존 요리 모션")
    seats = page.evaluate("() => window.__w3d.seat.list()")
    q = [s for s in seats if s["zone"] == "퀸쿡존"]
    print("    퀸쿡존 자리", len(q), [s["i"] for s in q])
    page.evaluate("(i) => { window.__w3d.seat.sit(i); }", q[0]["i"])
    page.wait_for_timeout(700)
    m1 = page.evaluate("() => window.__w3d.players.mine()")
    expect("앉으면 cook=true", m1.get("cook") is True and m1.get("cookVisible") is True, m1)
    page.evaluate("() => { window.__w3d.players.focus();"
                  " window.__w3d.players.setCam(3.0, .38, 4.6); }")
    page.wait_for_timeout(1100)
    canvas_shot(page, "a_queen_cook")
    page.screenshot(path=OUT + "/a_queen_screen.png")

    print("== 5) 다른 사람 화면에서도 요리 중")
    ctx2 = browser.new_context(**IPHONE)
    page2, errs2 = enter(ctx2, "구경꾼", "b")
    page2.evaluate("() => { window.__w3d.players.tp(-17.2, 21.5); window.__w3d.players.focus();"
                   " window.__w3d.players.setCam(3.14, .42, 6.0); }")
    page2.wait_for_timeout(2000)
    other = page2.evaluate("() => window.__w3d.players.remote('화면점검이')")
    print("    남이 본 나:", other)
    expect("다른 화면에서 cook=true",
           other and other.get("cook") is True and other.get("cookVisible") is True,
           other)
    expect("팔이 요리 자세(왼팔 -1.0 근처)", other and other["arms"][0] < -0.6, other)
    canvas_shot(page2, "b_remote_cook")

    print("== 6) 일어나면 바로 복귀")
    page.evaluate("() => window.__w3d.seat.stand()")
    page.wait_for_timeout(1600)
    m2 = page.evaluate("() => window.__w3d.players.mine()")
    expect("내 캐릭터 cook=false·소품 숨김",
           m2.get("cook") is False and m2.get("cookVisible") is False, m2)
    other2 = page2.evaluate("() => window.__w3d.players.remote('화면점검이')")
    print("    남이 본 나(일어난 뒤):", other2)
    expect("다른 화면도 cook=false", other2 and other2.get("cook") is False, other2)

    print("== 7) 옷장 암웨이 뱃지")
    page2.evaluate("() => window.__w3d.zone.close()")
    page2.evaluate("() => window.__w3d.zone.shop('outfit')")
    page2.wait_for_timeout(900)
    info = page2.evaluate("""() => ({
      badges: [...document.querySelectorAll('.amway-badge')].length,
      rows: [...document.querySelectorAll('.shop-row .info')].map(e => e.innerText),
      text: document.getElementById('sheetBody').innerText})""")
    brand_rows = [t for t in info["rows"] if "암웨이" in t]
    print("    뱃지 %d개 / 브랜드줄 %r" % (info["badges"], brand_rows[:2]))
    expect("암웨이 뱃지 표시", info["badges"] >= 3, info["badges"])
    expect("'암웨이 딱지' 글씨 없음", "딱지" not in info["text"])
    page2.screenshot(path=OUT + "/b_wardrobe.png")

    print("== 8) 콘솔")
    expect("콘솔 오류 없음(A)", not errs, errs[:3])
    expect("콘솔 오류 없음(B)", not errs2, errs2[:3])
    ctx2.close()
    ctx.close()
    browser.close()

print("\n결과: %s" % ("모두 통과" if not FAIL else "실패 %d개" % len(FAIL)))
for f in FAIL:
    print("  ✗ " + f)
sys.exit(1 if FAIL else 0)
