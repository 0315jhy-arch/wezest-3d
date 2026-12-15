"""2026-12-15 네 가지 + 세 가지 = 일곱 건 — 화면에서 실제로 확인한다.

1. 퀸쿡존 — 요리를 마치고 일어나 걸을 때 고개가 정면(0)
2. 더마존 — 이젤 액자가 받침 턱 위에 딱 앉는다
3. 안내원끼리 겹치지 않는다 (20초 시뮬레이션 최소 거리)
4. 파이토카페 앞 — 것모닝 레시피 이젤 액자 + 누르면 크게 보기
5. 사진첩 — 피드/사진찍기/사진첩으로 올린 사진이 열자마자 목록에 이미지로
6. 사업 설명존 — HUD 에 '약속·소원 트리' 대신 '사업설명 퀴즈'
7. 독서존 — 소파에 다리가 파묻히지 않고, 책을 들고 고개 숙여 읽는다

실행: sh bench/fixes_1215d.sh
결과: bench/results/d7_*.png · downloads/wezest-3d-1215d/ 로 복사
"""
import base64
import json
import os
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5088"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)

IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 3,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}

PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAAAOklEQVR4"
       "nO3OMQEAAAgDoC251a3gLwqgOXFSAgQIECBAgAABAgQIECBAgAABAgQIECBAgAABAgQIECDw"
       "LzxwAAH2m1RXAAAAAElFTkSuQmCC")
def _data_url(path, mime="image/jpeg"):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", path), "rb") as f:
        return "data:%s;base64,%s" % (mime, base64.b64encode(f.read()).decode())


JPG1 = _data_url("static/derma-care-plan.jpg")
JPG2 = _data_url("static/gut-morning-recipe.jpg")

fails = []


def expect(name, ok, detail=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  ← " + str(detail)) if detail else ""))
    if not ok:
        fails.append(name)


def clear_popup(page):
    """아이폰 푸시 안내 시트가 화면을 가리지 않게 치운다."""
    page.evaluate("() => {const n = document.getElementById('pushSheet'); if (n) n.remove();}")


def view(page, name, cam, look, fov=None):
    """프레임 루프를 멈추고 카메라를 놓은 뒤 화면(캔버스)을 찍는다."""
    clear_popup(page)
    page.evaluate("""([c, l, f]) => {
      const b = window.__w3d;
      b.players.stop();
      if (f) { b.camera.fov = f; b.camera.updateProjectionMatrix(); }
      b.camera.position.set(c[0], c[1], c[2]);
      b.camera.lookAt(l[0], l[1], l[2]);
      b.renderer.render(b.scene, b.camera);
    }""", [cam, look, fov])
    if fov:
        page.wait_for_timeout(120)
        page.evaluate("() => {const c = window.__w3d.camera; c.fov = 55; c.updateProjectionMatrix();}")
    page.wait_for_timeout(160)
    print("   [view]", name, page.evaluate(
        "() => ({stopped: !!window.__w3dStopped, cam: [Math.round(__w3d.camera.position.x*10)/10,"
        "Math.round(__w3d.camera.position.y*10)/10,Math.round(__w3d.camera.position.z*10)/10]})"))
    page.locator("#scene canvas").screenshot(
        path=os.path.join(OUT, "d7_%s.png" % name), timeout=60000)


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--no-sandbox"])
        ctx = b.new_context(**IPHONE)
        page = ctx.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(BASE + "/?shot=1&manual=1", wait_until="load", timeout=120000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                               timeout=120000)
        page.fill("#nameInput", "정하연")
        page.click("#enterBtn")
        page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
        page.wait_for_timeout(2400)
        clear_popup(page)

        # ------------------------------------------------------ 1) 퀸쿡 고개 복원
        print("· 1) 퀸쿡 — 요리 뒤 일어나 걸을 때 고개 정면")
        seats = page.evaluate("() => window.__w3d.seat.list()")
        q = [s for s in seats if s["zone"] == "퀸쿡존"]
        expect("퀸쿡 자리가 있다", bool(q), len(q))
        if q:
            page.evaluate("(i) => window.__w3d.seat.sit(i)", q[0]["i"])
            page.wait_for_timeout(3200)
            cook = page.evaluate("() => window.__w3d.fix4.cookHead()")
            expect("요리 중에는 고개를 든다(head < -.15)",
                   bool(cook) and cook["head"] < -.15 and cook["cook"], cook)
            page.evaluate("() => window.__w3d.players.hideMe(false)")
            page.evaluate("() => window.__w3d.players.setCam(1.60, .34, 8.2)")
            page.wait_for_timeout(2200)
            clear_popup(page)
            page.screenshot(path=os.path.join(OUT, "d7_1a_cook.png"))
            page.evaluate("() => window.__w3d.seat.stand()")
            page.wait_for_timeout(500)
            stand = page.evaluate("() => window.__w3d.fix4.cookHead()")
            expect("일어나면 바로 고개가 정면(head == 0)",
                   bool(stand) and abs(stand["head"]) < .001 and not stand["cook"], stand)
            # 실제로 걸어 보기 — 고개가 하늘을 보지 않는지 (트인 광장에서)
            page.evaluate("() => window.__w3d.players.tp(-14, 6)")
            page.wait_for_timeout(500)
            page.evaluate("() => window.__w3d.players.setCam(2.4, .22, 6.6)")
            page.wait_for_timeout(1200)
            start = page.evaluate("() => window.__w3d.players.mine()")
            page.keyboard.down("ArrowDown")      # 카메라 쪽으로 걸어와 얼굴이 보이게
            page.wait_for_timeout(1600)
            walking = page.evaluate("() => window.__w3d.fix4.cookHead()")
            moved = page.evaluate("() => window.__w3d.players.mine()")
            clear_popup(page)
            page.screenshot(path=os.path.join(OUT, "d7_1b_walk.png"))
            page.keyboard.up("ArrowDown")
            page.evaluate("() => window.__w3d.players.start()")
            expect("걷는 동안에도 고개가 정면(head == 0)",
                   bool(walking) and abs(walking["head"]) < .001, walking)
            expect("실제로 앞으로 걸었다", abs(moved["x"] - start["x"]) +
                   abs(moved["z"] - start["z"]) > .4, (moved, start))
            page.evaluate("() => window.__w3d.fix4.sim(1)")
            after = page.evaluate("() => window.__w3d.fix4.cookHead()")
            expect("그 뒤로도 고개가 정면을 유지한다", abs(after["head"]) < .001, after)

        # ------------------------------------------------------ 2) 더마 이젤 액자
        print("· 2) 더마존 이젤 — 액자가 받침 턱 위에 앉는다")
        fit = page.evaluate("() => window.__w3d.fix4.seatFit('derma')")
        expect("더마 액자의 액자·받침 턱을 찾았다", bool(fit), fit)
        if fit:
            expect("액자 밑면이 받침 턱 위에 딱 앉아 있다(|gap| ≤ 0.02)",
                   abs(fit["gap"]) <= .02, fit)
            expect("액자가 턱 아래로 내려와 있지 않다", fit["frameBottom"] >= fit["trayTop"] - .02,
                   fit)
        ez = page.evaluate("() => window.__w3d.fix4.easels()")
        derma = [e for e in ez if e["label"] == "더마"]
        expect("더마 액자에 케어 플랜 그림(800×1068)",
               bool(derma) and [800, 1068] in derma[0]["texs"], derma and derma[0]["texs"])
        de = derma[0] if derma else {"x": 46.4, "z": -17.1}
        view(page, "2_derma_easel", [de["x"] - 6.4, 2.9, de["z"] + 4.6],
             [de["x"], 1.5, de["z"]])
        page.evaluate("() => window.__w3d.players.start()")

        # ------------------------------------------------------ 3) 안내원 간격
        print("· 3) 안내원끼리 겹치지 않는다")
        gap = page.evaluate("() => window.__w3d.fix4.gap()")
        secs = page.evaluate("() => window.__w3d.fix4.sectors()")
        expect("안내원 최소 간격 2.2m", abs(gap - 2.2) < .01, gap)
        expect("순회 구역 5곳이 모두 빈 자리다", all(s["free"] for s in secs), secs)
        page.evaluate("() => window.__w3d.fix4.sim(10)")     # 자리 잡을 시간
        run1 = page.evaluate("() => window.__w3d.fix4.sim(20)")
        run2 = page.evaluate("() => window.__w3d.fix4.sim(20)")
        for i, r in enumerate((run1, run2)):
            expect("%d번째 20초 — 안내원 쌍 최소 거리 ≥ 2.1m" % (i + 1),
                   r["minPair"] >= 2.1, r)
            expect("%d번째 20초 — 사물에 박힌 프레임 0" % (i + 1), r["bad"] == 0,
                   r["badNames"])
        # 여러 방향 후보 중 '안내원이 두 명 이상 화면 안에 드는' 쪽에서 찍는다
        page.evaluate("() => window.__w3d.fix4.sim(6)")
        npc = page.evaluate("() => window.__w3d.fix9.npcs()")
        print("   안내원 자리:", [(n["name"], round(n["x"]), round(n["z"])) for n in npc])
        cams = [([-42, 4.2, 30], [20, 1.0, -10]), ([-42, 5.0, -30], [20, 1.0, 10]),
                ([42, 4.2, -30], [-20, 1.0, 10]), ([42, 4.2, 30], [-20, 1.0, -10]),
                ([-20, 4.5, -26], [24, 1.2, -4]), ([30, 5.0, 28], [-16, 1.2, -6]),
                ([0, 5.5, 30], [0, 1.4, -30]), ([0, 5.5, -30], [0, 1.4, 30])]
        best = page.evaluate("""([cs, ns]) => {
          const b = window.__w3d, out = [];
          cs.forEach(([c, l]) => {
            const dx = l[0] - c[0], dz = l[2] - c[2], L = Math.hypot(dx, dz) || 1;
            const ax = dx / L, az = dz / L, seen = [];
            ns.forEach(p => {
              const vx = p.x - c[0], vz = p.z - c[2], d = Math.hypot(vx, vz);
              if (d < 4 || d > 45) return;
              const cos = (vx * ax + vz * az) / d;
              if (cos > 0.93) seen.push(p.name);       /* 좌우 ±21° 안 */
            });
            out.push({c, l, seen: seen});
          });
          out.sort((a, b2) => b2.seen.length - a.seen.length);
          return out[0];}""", [cams, npc])
        print("   가장 많이 보이는 방향:", best["c"], best["seen"])
        view(page, "3_npcs", best["c"], best["l"])
        page.evaluate("() => window.__w3d.players.start()")

        # ------------------------------------------------------ 4) 카페 이젤 액자
        print("· 4) 파이토카페 앞 것모닝 레시피 이젤")
        ez = page.evaluate("() => window.__w3d.fix4.easels()")
        cafe = [e for e in ez if e["label"] == "것모닝"]
        expect("카페 앞에 이젤 액자가 있다", bool(cafe) and cafe[0]["meshes"] >= 6, cafe)
        if cafe:
            c = cafe[0]
            expect("액자에 것모닝 레시피 그림(1170×1460)",
                   [1170, 1460] in c["texs"], c["texs"])
            expect("액자를 누르면 그림 크게 보기(planImage)",
                   (c["act"] or {}).get("type") == "planImage" and
                   "gut-morning-recipe" in ((c["act"] or {}).get("src") or ""), c["act"])
            obs = page.evaluate("() => window.__w3d.fix9.obstacles()")
            near = [o for o in obs if abs(o["x"] - c["x"]) < 1.2 and abs(o["z"] - c["z"]) < 1.2]
            expect("액자 자리가 장애물로 등록돼 있다", bool(near), near)
            fitc = page.evaluate("() => window.__w3d.fix4.seatFit('cafe')")
            expect("카페 액자도 받침 턱 위에 앉아 있다",
                   bool(fitc) and abs(fitc["gap"]) <= .02, fitc)
            view(page, "4_cafe_easel", [c["x"] + 8.4, 3.5, c["z"] + 8.0],
                 [c["x"], 1.6, c["z"]])
        page.evaluate("() => window.__w3d.players.start()")
        # 실제로 눌러서 모달이 열리는지
        page.evaluate("() => window.__w3d.fix4.openRecipe()")
        page.wait_for_timeout(1200)
        img = page.evaluate("""() => {const i = document.querySelector('#sheetBody img');
          return i ? {src: i.getAttribute('src'), w: i.naturalWidth, h: i.naturalHeight} : null;}""")
        expect("액자를 누르면 레시피 그림이 크게 열린다",
               bool(img) and img["w"] == 1170 and "gut-morning-recipe" in (img["src"] or ""), img)
        clear_popup(page)
        page.screenshot(path=os.path.join(OUT, "d7_4b_cafe_modal.png"))
        page.evaluate("() => window.__w3d.zone.close()")
        # 서버가 그림을 내려 주는지
        code = page.evaluate("""async () => {const r = await fetch('/static/gut-morning-recipe.jpg');
           return {status: r.status, len: (await r.blob()).size};}""")
        expect("서버가 /static/gut-morning-recipe.jpg 를 내려 준다",
               code["status"] == 200 and code["len"] > 10000, code)

        # ------------------------------------------------------ 5) 사진첩
        print("· 5) 사진첩 — 어느 길로 올린 사진이든 열자마자 보인다")
        page.evaluate("""async (png) => {
          await fetch('/api/feed', {method:'POST', headers:{'Content-Type':'application/json'},
            body: JSON.stringify({name:'정하연', text:'오늘 라운지에서 한 컷', photo:png, kind:'feed'})});
        }""", JPG1)
        page.evaluate("""async (jpg) => {
          await fetch('/api/album', {method:'POST', headers:{'Content-Type':'application/json'},
            body: JSON.stringify({name:'정하연', photo:jpg, caption:'사진첩에 직접'})});
        }""", JPG2)
        page.evaluate("() => window.__w3d.zc.drop('album')")
        page.evaluate("() => window.__w3d.zone.album()")
        page.wait_for_timeout(2200)
        alb = page.evaluate("""() => {
          const figs = [...document.querySelectorAll('.album-grid figure')];
          const imgs = figs.map(f => {const i = f.querySelector('img');
            return {w:i.naturalWidth, h:i.naturalHeight, complete:i.complete,
                    cap:(f.querySelector('figcaption')||{}).textContent||''};});
          return {n:figs.length, imgs:imgs,
                  note:(document.querySelector('#sheetBody .sheet-note')||{}).textContent||''};}""")
        expect("사진첩에 올린 사진이 목록에 이미지로 바로 보인다",
               alb["n"] >= 1 and all(i["w"] > 0 and i["complete"] for i in alb["imgs"]), alb)
        expect("피드로 올린 사진도 사진첩에 함께 보인다",
               any("📰" in i["cap"] for i in alb["imgs"]), alb["imgs"])
        expect("사진 두 장이 모두 그려졌다", sum(1 for i in alb["imgs"] if i["w"] > 0) >= 2, alb)
        clear_popup(page)
        page.screenshot(path=os.path.join(OUT, "d7_5_album.png"))
        page.evaluate("() => window.__w3d.zone.close()")
        api = page.evaluate("""async () => {const r = await fetch('/api/album');
           const d = await r.json(); return (d.photos||[]).map(p => ({src:p.src, name:p.name}));}""")
        expect("서버 목록에 사진첩·피드 사진이 함께 있다",
               any(p["src"] == "album" for p in api) and any(p["src"] == "feed" for p in api), api)

        # ------------------------------------------------------ 6) 사업 설명존 HUD
        print("· 6) 사업 설명존 — HUD 에 사업설명 퀴즈")
        seats = page.evaluate("() => window.__w3d.seat.list()")
        ex = [s for s in seats if s["zone"] == "사업 설명존"]
        expect("사업 설명존 자리가 있다", bool(ex), len(ex))
        if ex:
            page.evaluate("(i) => window.__w3d.seat.sit(i)", ex[0]["i"])
            page.wait_for_timeout(1400)
            page.evaluate("() => window.__w3d.players.hideMe(false)")
            view(page, "6_explain_hud",
                 [ex[0]["x"] + 7.4, 2.7, ex[0]["z"] + 2.6], [ex[0]["x"], 1.55, ex[0]["z"]])
            page.evaluate("() => window.__w3d.players.start()")
            page.wait_for_timeout(600)
            btns = page.evaluate("""() => [...document.querySelectorAll('#hudActions button')]
               .map(b => b.textContent.trim())""")
            expect("HUD 에 '사업설명 퀴즈' 버튼이 있다",
                   any("사업설명 퀴즈" in x for x in btns), btns)
            expect("'약속'·'소원 트리' 버튼은 없다",
                   not any("약속" in x or "소원" in x for x in btns), btns)
            expect("'10코어 판' 은 그대로 있다", any("10코어" in x for x in btns), btns)
            page.evaluate("""() => [...document.querySelectorAll('#hudActions button')]
               .find(b => b.textContent.includes('사업설명 퀴즈')).click()""")
            page.wait_for_timeout(1400)
            title = page.evaluate("() => document.getElementById('sheetTitle').textContent")
            opts = page.query_selector_all("#eqBox [data-eq-opt]")
            expect("버튼을 누르면 사업설명 퀴즈가 열린다",
                   ("퀴즈" in title or "사업 설명" in title) and len(opts) == 3, (title, len(opts)))
            page.evaluate("() => window.__w3d.zone.close()")
            page.evaluate("() => window.__w3d.seat.stand()")
            page.wait_for_timeout(400)

        # ------------------------------------------------------ 7) 독서존
        print("· 7) 독서존 — 다리가 파묻히지 않고 책을 읽는다")
        seats = page.evaluate("() => window.__w3d.seat.list()")
        book = [s for s in seats if s["zone"] == "책읽기존"]
        expect("독서존 자리 3개", len(book) >= 3, len(book))
        if book:
            sofa = book[0]
            page.evaluate("(i) => window.__w3d.seat.sit(i)", sofa["i"])
            page.wait_for_timeout(1600)
            me = page.evaluate("() => window.__w3d.players.mine()")
            pick = page.evaluate("""() => {const m = window.__w3d.players.me();
              return {reading:!!m.reading, book:!!(m.readG && m.readG.visible),
                      head:+m.headG.rotation.x.toFixed(3),
                      armL:+m.armL.rotation.x.toFixed(2),
                      armR:+m.armR.rotation.x.toFixed(2),
                      bodyY:+m.body.position.y.toFixed(3)};}""")
            expect("소파 앉는 높이가 방석 위로 올라갔다(엉덩이 관절 ≥ 1.2)",
                   sofa["y"] >= 1.2, sofa["y"])
            expect("소파에 앉은 캐릭터가 방석 위에 있다",
                   abs(me["y"] - (sofa["y"] - .2)) < .01, me)
            expect("앉으면 책을 들고 있다", pick["book"], pick)
            expect("고개를 살짝 숙여 책을 본다(head > .15)", pick["head"] > .15, pick)
            expect("양손을 앞으로 올려 책을 잡는다",
                   pick["armL"] < -.5 and pick["armR"] < -.5, pick)
            page.evaluate("() => window.__w3d.players.hideMe(false)")
            view(page, "7a_book_sofa", [-37.4, 2.25, 28.4], [-42.9, 1.62, 26.7])
            page.evaluate("() => window.__w3d.players.start()")
            page.evaluate("() => window.__w3d.seat.stand()")
            page.wait_for_timeout(600)
            gone = page.evaluate("() => {const m = window.__w3d.players.me();"
                                 "return {reading:!!m.reading, book:!!(m.readG&&m.readG.visible)};}")
            expect("일어나면 책을 내려놓는다", not gone["reading"] and not gone["book"], gone)
            page.evaluate("(i) => window.__w3d.seat.sit(i)", book[1]["i"])
            page.wait_for_timeout(1500)
            ch = page.evaluate("() => window.__w3d.players.mine()")
            view(page, "7b_book_chair", [-31.0, 3.1, 16.2], [-39.3, 1.5, 21.8])
            page.evaluate("() => window.__w3d.players.start()")
            expect("독서존 의자도 방석 위에 앉는다(엉덩이 관절 ≥ 1.1)",
                   book[1]["y"] >= 1.1, book[1]["y"])
            page.evaluate("() => window.__w3d.seat.stand()")

        expect("페이지 오류가 없다", not errs, errs[:3])
        b.close()

    print()
    if fails:
        print("실패 %d건: %s" % (len(fails), ", ".join(fails)))
        sys.exit(1)
    print("전부 통과")


if __name__ == "__main__":
    main()
