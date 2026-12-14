"""빅제품 진열대 — 더마 아키텍트·리플렉서 1699 점검 (헤드리스 크롬, 아이폰 크기).

확인하는 것
  1. 진열대 제품 5개가 모두 bigProduct 로 잡혀 있는지
  2. 진열대의 더마·리플렉서를 화면에서 실제로 눌렀을 때,
     10분 타이머(ztClock·▶ 시작)가 아니라 **제품 설명**이 뜨는지
     (제목에 제품 이름, '다른 설명 듣기'·'빅제품 전체 보기' 버튼)
  3. '다른 설명 듣기'가 다른 문장을 보여 주고, '빅제품 전체 보기'가 빅제품 진열 존을 여는지
  4. 동쪽 체험존의 더마·리플렉서 타이머 시트는 그대로인지 (타이머가 사라지면 안 됨)
  5. 콘솔·페이지 오류 0건
  6. 스크린샷 — bench/results/big_products_updated.png · derma_sheet.png · reflexer_sheet.png

실행: sh bench/big_products.sh
"""
import base64
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5063"
NAME = "진열점검이"
FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


# 터치 좌표는 CSS 픽셀이라 배율은 1로 둔다 (헤드리스는 소프트웨어 렌더라 무겁다)
IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 1,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}

SHEET = """() => {
  const body = document.getElementById('sheetBody');
  const txt = (body.innerText || '').replace(/\\s+/g, ' ');
  return {open: document.getElementById('sheetScrim').classList.contains('open'),
    title: document.getElementById('sheetTitle').textContent,
    text: txt,
    more: !!document.getElementById('prodMore'),
    all: !!document.getElementById('prodAll'),
    clock: !!document.getElementById('ztClock'),
    timerToggle: !!document.getElementById('ztToggle')};
}"""


def settle(page, pid, tries=30):
    """카메라가 제품 앞으로 다 올 때까지(화면 좌표가 두 번 연속 같아질 때까지) 기다린다."""
    last = None
    for _ in range(tries):
        pos = page.evaluate("(id) => window.__w3d.big.screenOf(id)", pid)
        if pos and last and abs(pos["x"] - last["x"]) < 1.0 \
           and abs(pos["y"] - last["y"]) < 1.0:
            return pos
        last = pos
        page.wait_for_timeout(400)
    return last


def run():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        ctx = b.new_context(**IPHONE)
        page = ctx.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
        page.on("console", lambda m: errs.append("console:" + m.text)
                if m.type == "error" else None)
        page.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                               timeout=90000)
        page.fill("#nameInput", NAME)
        page.click("#enterBtn")
        page.wait_for_function(
            "() => !window.__w3d.players.intro()", timeout=40000)
        page.wait_for_timeout(1200)

        print("== 1) 진열대 제품이 모두 눌을 수 있는 빅제품인가")
        ids = page.evaluate("() => window.__w3d.big.ids()")
        print("   진열대 id:", ids)
        expect("진열대 제품 5개", len(ids) == 5, ids)
        expect("더마·리플렉서가 진열대에 있음",
               "derma" in ids and "reflexer" in ids, ids)
        acts = page.evaluate("() => window.__w3d.big.ids().map(id => "
                             "[id, window.__w3d.big.act(id)])")
        expect("모두 bigProduct 동작으로 잡힘",
               all(a and a[1] and a[1].get("type") == "bigProduct" for a in acts), acts)

        print("\n== 2) 진열대 앞으로 가서 제품을 실제로 눌러 본다")
        page.evaluate("""() => { const b = window.__w3d;
          b.players.hideMe(true); }""")

        for pid, label in (("derma", "더마 아키텍트"), ("reflexer", "리플렉서 1699")):
            print("\n-- %s" % label)
            # 제품 정면에 서서 그 제품이 화면 가운데 오게 카메라를 둔다
            w = page.evaluate("(id) => window.__w3d.big.pos(id)", pid)
            page.evaluate("""([z]) => { const b = window.__w3d;
              b.players.tp(-38.3, z);
              b.players.setCam(Math.PI / 2, .26, 4.2); }""", [w["z"]])
            page.wait_for_timeout(1500)
            pos = settle(page, pid)
            expect("%s 진열대 위치를 화면에서 찾음" % label,
                   pos and pos.get("onScreen"), pos)
            if not pos or not pos.get("onScreen"):
                continue
            hit = page.evaluate("([x, y]) => window.__w3d.players.pick(x, y)",
                                [pos["x"], pos["y"]])
            near = (hit or {}).get("hits") or []
            print("   pick:", near[:1])
            expect("%s 를 누르면 bigProduct 가 잡힘" % label,
                   bool(near) and (near[0].get("act") or {}).get("id") == pid, near[:1])
            page.evaluate("() => window.__w3d.zone.close()")
            page.touchscreen.tap(pos["x"], pos["y"])
            page.wait_for_timeout(700)
            s = page.evaluate(SHEET)
            print("   시트:", s["title"], "|", s["text"][:70])
            expect("%s 눌렀을 때 시트가 열림" % label, s["open"], s)
            expect("%s — 타이머가 아니라 제품 설명" % label,
                   s["more"] and s["all"] and not s["clock"] and not s["timerToggle"], s)
            expect("%s — 제목이 제품 이름" % label, label in s["title"], s["title"])
            first = s["text"]
            page.evaluate("() => document.getElementById('prodMore').click()")
            page.wait_for_timeout(500)
            s2 = page.evaluate(SHEET)
            expect("%s — '다른 설명 듣기'가 다른 문장을 보여 줌" % label,
                   s2["open"] and s2["text"] != first and len(s2["text"]) > 10,
                   (first[:40], s2["text"][:40]))
            page.evaluate("() => document.getElementById('prodAll').click()")
            page.wait_for_timeout(900)
            s3 = page.evaluate(SHEET)
            expect("%s — '빅제품 전체 보기'가 빅제품 진열 존을 엶" % label,
                   s3["open"] and "빅제품" in s3["title"], s3["title"])
            if pid == "derma":
                page.evaluate("() => window.__w3d.big.tap('derma')")
                page.wait_for_timeout(400)
                page.screenshot(path="bench/results/derma_sheet.png",
                                animations="disabled")
            else:
                page.evaluate("() => window.__w3d.big.tap('reflexer')")
                page.wait_for_timeout(400)
                page.screenshot(path="bench/results/reflexer_sheet.png",
                                animations="disabled")
            page.evaluate("() => window.__w3d.zone.close()")

        print("\n== 3) 동쪽 체험존의 10분 타이머는 그대로인가")
        for zone, label in (("derma", "더마 아키텍트 체험존"), ("reflexer", "리플렉서 발마사지존")):
            page.evaluate("(z) => window.__w3d.zone.open(z)", zone)
            page.wait_for_timeout(1600)
            s = page.evaluate(SHEET)
            print("   %s:" % label, s["title"], "| 타이머", s["clock"])
            expect("%s 는 여전히 타이머" % label,
                   s["open"] and s["clock"] and s["timerToggle"], s)
            page.evaluate("() => window.__w3d.zone.close()")

        print("\n== 4) 진열대가 잘 보이는 스크린샷")
        page.evaluate("""() => { const b = window.__w3d;
          b.players.tp(-37.2, -11.9);
          b.players.setCam(Math.PI / 2, .30, 5.6); }""")
        page.wait_for_timeout(2200)
        page.screenshot(path="bench/results/big_products_screen.png",
                        animations="disabled")
        # 가로 화면 — 진열대 다섯 제품이 한눈에 보이게 (3D 화면만, 새 창에서)
        ctx2 = b.new_context(viewport={"width": 1000, "height": 560},
                             device_scale_factor=2, is_mobile=True, has_touch=True)
        page2 = ctx2.new_page()
        page2.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
        page2.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                                timeout=90000)
        page2.fill("#nameInput", NAME)
        page2.click("#enterBtn")
        page2.wait_for_function("() => !window.__w3d.players.intro()", timeout=40000)
        page2.wait_for_timeout(1500)
        page2.evaluate("() => window.__w3d.players.hideMe(true)")
        page2.wait_for_timeout(600)
        url = page2.evaluate("""() => { const b = window.__w3d;
          b.players.stop();
          b.camera.position.set(-31.2, 3.1, -11.9);
          b.camera.lookAt(-40.3, 2.7, -11.9);
          b.camera.updateMatrixWorld();
          b.renderer.render(b.scene, b.camera);
          return b.renderer.domElement.toDataURL('image/jpeg', .94); }""")
        ctx2.close()
        with open("bench/results/big_products_updated.png", "wb") as f:
            f.write(base64.b64decode(url.split(",")[1]))
        print("   bench/results/big_products_updated.png 저장 (%d bytes)" % len(url))

        expect("전체 오류 0건", not errs, errs[:5])
        ctx.close()
        b.close()


run()
print()
if FAIL:
    print("실패 %d건: %s" % (len(FAIL), ", ".join(FAIL[:12])))
    sys.exit(1)
print("전부 통과")
