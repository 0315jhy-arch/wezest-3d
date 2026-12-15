"""2026-12-15 수정 5건 — 하연 님께 보여드릴 화면 캡처 (아이폰 크기, 3배 해상도).
결과: bench/results/final_*.png  → downloads/ 로 복사해 전달한다.
실행: sh bench/shots_1215.sh
"""
import base64
import os
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5076"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)

IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 3,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}


def canvas_shot(page, name, cam, look):
    """프레임 루프를 잠시 멈추고 카메라를 직접 놓아 찍는다(캔버스만)."""
    url = page.evaluate("""([c, l]) => {
      const b = window.__w3d;
      b.players.stop();
      const cm = b.camera;
      cm.position.set(c[0], c[1], c[2]);
      cm.lookAt(l[0], l[1], l[2]);
      b.renderer.render(b.scene, cm);
      const url = b.renderer.domElement.toDataURL('image/jpeg', .92);
      b.players.start();
      return url;
    }""", [cam, look])
    open(os.path.join(OUT, name), "wb").write(
        base64.b64decode(url.split(",")[1]))


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--no-sandbox"])
        ctx = b.new_context(**IPHONE)
        page = ctx.new_page()
        page.on("pageerror", lambda e: print("PAGEERROR", e))
        page.goto(BASE + "/?manual=1", wait_until="load", timeout=120000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                               timeout=120000)
        page.fill("#nameInput", "정하연")
        page.click("#enterBtn")
        page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
        page.wait_for_timeout(2500)
        # 이름표·말풍선이 화면을 가리지 않게 살짝 멀리
        page.evaluate("() => window.__w3d.players.setCam(2.9, .40, 12)")

        # 1) 더보기 메뉴 (10코어 판·약속·한마디 빠진 모습)
        page.evaluate("() => document.getElementById('moreBtn').click()")
        page.wait_for_timeout(900)
        page.screenshot(path=os.path.join(OUT, "final_1_more_menu.png"))
        page.evaluate("() => document.getElementById('menu').classList.remove('open')")
        print("  더보기 메뉴")

        # 2) 10코어 판 + 피드 공유 버튼
        page.evaluate("""() => {
          window.__w3d.zone.stamp();
        }""")
        page.wait_for_timeout(400)
        page.evaluate("""() => {
          document.querySelector('#sheetBody [data-row="book"] .chk').click();
        }""")
        page.wait_for_timeout(1400)
        page.screenshot(path=os.path.join(OUT, "final_2_stamp_share.png"))
        print("  10코어 판")

        # 3) 공유 시트(요약 미리 채워짐)
        page.evaluate("() => document.getElementById('coreShareBtn').click()")
        page.wait_for_timeout(900)
        page.fill("#coreShareNote", "오늘도 하나씩 채웠어요 💛")
        page.wait_for_timeout(400)
        page.screenshot(path=os.path.join(OUT, "final_3_share_sheet.png"))
        print("  공유 시트")
        page.evaluate("() => window.__w3d.zone.close()")

        # 4) 퀸쿡존 — 책상 위 냄비 뚜껑 열고 요리
        q = [s for s in page.evaluate("() => window.__w3d.seat.list()")
             if s["zone"] == "퀸쿡존"]
        page.evaluate("(i) => window.__w3d.seat.sit(i)", q[0]["i"])
        page.wait_for_timeout(3200)
        key = page.evaluate("() => window.__w3d.queen.nearest()")
        pot = page.evaluate("(k) => window.__w3d.queen.pos(k)", key)
        px, py, pz = pot["x"], pot["y"], pot["z"]
        canvas_shot(page, "final_4_queen_cook.jpg",
                    [px + 5.0, py + 2.5, pz - 2.2],
                    [px - 0.3, 1.62, pz - 0.6])
        print("  퀸쿡 요리", pot)
        page.evaluate("() => window.__w3d.seat.stand()")
        page.wait_for_timeout(1200)

        # 5) 더마 아키텍트 — 의자 + 화장대 + 아치 거울
        d = [s for s in page.evaluate("() => window.__w3d.seat.list()")
             if s["zone"] == "더마 아키텍트" and s["timer"] == "derma"]
        page.evaluate("(i) => window.__w3d.seat.sit(i)", d[0]["i"])
        page.wait_for_timeout(2200)
        sx, sz = d[0]["x"], d[0]["z"]
        canvas_shot(page, "final_5_derma_chair.jpg",
                    [sx - 3.2, 2.35, sz - 2.6], [sx + 1.3, 1.9, sz + 0.1])
        print("  더마 의자+거울")
        page.evaluate("() => window.__w3d.seat.stand()")
        b.close()


if __name__ == "__main__":
    main()
