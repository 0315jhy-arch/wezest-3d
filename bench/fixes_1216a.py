"""2026-12-16 퀸쿡존 액자 2건 — 화면에서 실제로 확인한다.

1. Amway A70 LONDON 액자를 퀸쿡존 '오른쪽 바깥' 남쪽 벽으로 옮기고 크게 건다
   (퀸쿡존 주방 검은 벽과 독서존 소파 사이 빈 벽, 그림 높이 3.4m, 누르면 크게)
2. 퀸쿡존 선반 위에 사용자가 보낸 암웨이 퀸 사진 탁상 액자 3개
   (선반에 딱 앉아 있고, 각각 누르면 그 사진이 크게 열린다)

누르기는 앱의 탭 처리(players.pick → 실제 마우스 클릭)를 그대로 쓴다.
소프트웨어 GL 에서 한 브라우저로 오래 돌리면 렌더러가 죽는 일이 있어,
단계마다 브라우저를 새로 열고 확인한다.

실행: sh bench/fixes_1216a.sh
결과: bench/results/a16_*.png · downloads/wezest-3d-1216a/
"""
import json
import os
import shutil
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5096"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
DEST = "/workspace/downloads/wezest-3d-1216a"
os.makedirs(OUT, exist_ok=True)
os.makedirs(DEST, exist_ok=True)

IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}

P = 3.141592653589793

# 퀸쿡존(공간 확대 후) — 주방 검은 벽: x -31.52 ~ -19.56, 벽면 z ≈ 32.6
Q_WALL_L, Q_WALL_R = -31.52, -19.56
WALL_Z = 32.6
# 오른쪽 바깥 빈 벽: 퀸쿡 주방 벽 왼쪽 끝(-31.52) ~ 독서존 소파 오른쪽 끝(-38.82)
GAP_L, GAP_R = -38.82, -31.52
# 2026-12-18: 세 액자를 선반에서 '한 줄 아래 칸' — 뒤쪽 조리대(로컬 y 1.25) 위로 내리고 크게 키웠다.
COUNTER_TOP = 1.25 * 1.3        # ≈ 1.625 — 조리대 윗면
SHELF_BOTTOM = 3.06 * 1.3       # ≈ 3.98 — 아래 선반 밑면(액자 윗부분이 이 아래에 있어야 한다)
WALL_Z = 17.2 * 98 / 66 + 5.525 * 1.3   # ≈ 32.71 — 검은 벽 앞면
COUNTER_X = (-31.51, -19.55)    # 조리대(로컬 z ±4.6) 월드 x 범위
OLD_SHELF_TOP = 3.14 * 1.3      # ≈ 4.08 — 예전 액자가 앉아 있던 선반 윗면

SHELF_SRC = [("/static/queen-crown-set.jpg", [1170, 1253]),
             ("/static/queen-ti-features.jpg", [800, 1023]),
             ("/static/queen-induction.jpg", [1170, 1098])]

fails = []


def expect(name, ok, detail=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  ← " + str(detail)) if detail else ""))
    if not ok:
        fails.append(name)


def clear_popup(page):
    page.evaluate("() => {const n = document.getElementById('pushSheet'); if (n) n.remove();}")


def aim(page, cam, look):
    """카메라를 직접 놓고 한 번 그린다(프레임 루프는 잠시 멈춤)."""
    clear_popup(page)
    page.evaluate("""([c, l]) => {
      const b = window.__w3d;
      b.players.stop();
      b.camera.position.set(c[0], c[1], c[2]);
      b.camera.lookAt(l[0], l[1], l[2]);
      b.renderer.render(b.scene, b.camera);
    }""", [cam, look])
    page.wait_for_timeout(300)


def resume(page):
    page.evaluate("() => window.__w3d.players.start()")


def canvas_shot(page, name, copy=True):
    path = os.path.join(OUT, "a16_%s.png" % name)
    page.locator("#scene canvas").screenshot(path=path, timeout=60000)
    if copy:
        shutil.copy(path, os.path.join(DEST, "a16_%s.png" % name))
    print("   [shot]", name)


def shot(page, name, cam, look, copy=True):
    aim(page, cam, look)
    canvas_shot(page, name, copy)


def screen_point(page, name, dy=0.0, index=None):
    """씬에서 이름으로 찾은 물체(월드 위치)가 화면 어디인지 — 누를 좌표."""
    return page.evaluate("""([nm, dy, idx]) => {try {const b = window.__w3d;
      const found = [];
      b.scene.traverse(o => {if (o.name === nm) found.push(o);});
      if (!found.length) return {err: 'notfound'};
      const f = (idx === null || idx === undefined) ? found[0] : found[idx];
      if (!f) return {err: 'noidx'};
      f.updateWorldMatrix(true, true);
      const v = b.camera.position.clone().setFromMatrixPosition(f.matrixWorld);
      v.y += dy;
      v.project(b.camera);
      const vp = b.viewport().vp;
      return {x: Math.round((v.x * .5 + .5) * vp.w), y: Math.round((-v.y * .5 + .5) * vp.h),
              on: Math.abs(v.x) < .97 && Math.abs(v.y) < .97};
    } catch (e) {return {err: String((e && e.message) || e)};}}""",
                         [name, dy, index])


def pick_at(page, x, y):
    return page.evaluate("""([x, y]) => {const h = window.__w3d.players.pick(x, y);
      return h.hits.map(k => ({d: k.d, type: (k.act || {}).type || null,
        src: (k.act || {}).src || null}));}""", [x, y])


def sheet(page):
    return page.evaluate("""() => {const t = document.getElementById('sheetTitle');
      const i = document.querySelector('#sheetBody img');
      const sc = document.getElementById('sheetScrim');
      return {open: !!(sc && sc.classList.contains('open')),
              title: t ? t.textContent : null, img: i ? i.getAttribute('src') : null,
              w: i ? i.naturalWidth : 0};}""")


def reset_sheet(page):
    """닫힌 시트의 제목·그림이 DOM 에 남아 있으므로, 누르기 전에 지운다(가짜 통과 방지).
    알림 설정 시트·토스트가 화면 가운데를 덮고 있으면 탭이 캔버스에 닿지 않으므로 함께 치운다."""
    page.evaluate("""() => {const t = document.getElementById('sheetTitle');
      if (t) t.textContent = '—';
      const b = document.getElementById('sheetBody'); if (b) b.innerHTML = '';
      const p = document.getElementById('pushSheet'); if (p) p.remove();
      const to = document.getElementById('toast'); if (to) to.style.display = 'none';}""")


def tap_named(page, name, dy=0.0, index=None):
    """이름으로 찾은 물체를 화면에서 실제로 누른다(앱의 탭 처리 그대로)."""
    at = screen_point(page, name, dy, index)
    print("    좌표", json.dumps(at, ensure_ascii=False))
    if not at or "x" not in at or not at["on"]:
        return None, None, None
    probe = pick_at(page, at["x"], at["y"])
    print("    잡히는 것", probe[:3])
    try:
        print("    그 자리의 DOM", page.evaluate("(p) => {const e = document.elementFromPoint(p[0], p[1]);\n          return e ? (e.id || e.className || e.tagName) : null;}", [at["x"], at["y"]]))
    except Exception as e:
        print("    DOM ?", e)
    if not probe or probe[0]["type"] not in ("planImage", "zoneSheet"):
        return at, probe, None
    reset_sheet(page)
    page.mouse.click(at["x"], at["y"])
    page.wait_for_timeout(1100)
    got = sheet(page)
    try:
        print("    lastTap", page.evaluate("() => window.__w3d.players.lastTap || null"))
    except Exception as e:
        print("    lastTap ?", e)
    page.evaluate("() => window.__w3d.zone.close()")
    page.wait_for_timeout(450)
    return at, probe, got


def with_page(p, fn, tries=2):
    last = None
    for i in range(tries):
        b = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--no-sandbox"])
        try:
            page = b.new_context(**IPHONE).new_page()
            page.on("pageerror", lambda e: print("   PAGEERROR", e))
            page.goto(BASE + "/?shot=1&manual=1", wait_until="load", timeout=120000)
            page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                                   timeout=120000)
            page.fill("#nameInput", "정하연")
            page.click("#enterBtn")
            page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
            page.wait_for_timeout(2600)
            clear_popup(page)
            page.evaluate("() => window.__w3d.players.hideMe(true)")
            page.evaluate("""() => {window.__w3d.scene.traverse(o => {if (o.isMesh &&
              o.userData && o.userData.act && o.userData.act.type === 'cheer') o.visible = false;});}""")
            return fn(page)
        except Exception as e:
            last = e
            print("   (다시 시도 %d/%d: %s)" % (i + 1, tries, str(e).splitlines()[0]))
        finally:
            b.close()
    raise last


def phase_a70(page):
    print("· 1) Amway A70 LONDON — 퀸쿡존 오른쪽 바깥 벽에 크게")
    f = page.evaluate("() => window.__w3d.fix17.a70()")
    print("   ", json.dumps(f, ensure_ascii=False))
    expect("A70 액자가 있다", bool(f), f)
    if not f:
        return
    expect("그림이 A70 LONDON(1170×1489)이다", f["tex"] == [1170, 1489], f["tex"])
    expect("누르면 그림이 크게 열린다(planImage)", f["act"] == "planImage"
           and "amway-a70-london" in (f["src"] or ""), (f["act"], f["src"]))
    expect("퀸쿡존 '오른쪽 바깥' 벽 — 주방 검은 벽 왼쪽 끝보다 바깥이다",
           f["maxX"] <= Q_WALL_L + .1, (f["maxX"], Q_WALL_L))
    expect("독서존 소파·책장과 겹치지 않는다", f["minX"] >= GAP_L - .1, (f["minX"], GAP_L))
    expect("남쪽 벽면(z)에 붙어 있다", WALL_Z - 1.2 <= f["z"] <= WALL_Z + .6, f["z"])
    expect("그림 높이 3.2~3.8m 로 크다", bool(f.get("pic")) and 3.2 <= f["pic"][1] <= 3.8,
           f.get("pic"))
    expect("폭도 그만큼 크다(2.5m 이상)", f["w"] >= 2.5, f["w"])
    expect("액자 아래가 바닥·걸레받이 위에 뜬다", f["minY"] >= .6, f["minY"])
    expect("액자 위가 천장 몰딩 아래다", f["maxY"] <= 9.0, f["maxY"])
    expect("예전(1.66×2.05)보다 훨씬 크다", f["h"] >= 2.05 * 1.7 and f["w"] >= 1.66 * 1.5,
           (f["w"], f["h"]))
    expect("다른 벽면(창문 x -19.4~-5.9)과 겹치지 않는다", f["maxX"] < -19.5, f["maxX"])

    # ① 광장 쪽에서 본 화면 — 액자를 가운데 두고
    shot(page, "1_a70_plaza", (-24.0, 2.0, 12.0), (-33.0, 3.0, 32.4))
    # ② 바로 앞 정면
    aim(page, (-35.1, 2.4, 19.0), (-35.1, 2.9, 32.4))
    canvas_shot(page, "1_a70_front")
    # ③ 그 자리에서 실제로 눌러 본다
    at, probe, got = tap_named(page, "queenA70Frame")
    print("    시트", json.dumps(got, ensure_ascii=False))
    expect("광장에서 실제로 눌러 A70 그림이 크게 열린다",
           bool(got) and got["open"] and "amway-a70-london" in (got["img"] or "")
           and got["w"] == 1170, got)
    # ④ 넓게 — 퀸쿡존과 나란히
    shot(page, "1_a70_wide", (-22.0, 3.2, 6.0), (-31.0, 2.9, 32.4))
    resume(page)
    page.evaluate("() => window.__w3d.fix16.openA70()")
    page.wait_for_timeout(900)
    print("    모달", json.dumps(sheet(page), ensure_ascii=False))
    clear_popup(page)
    page.screenshot(path=os.path.join(OUT, "a16_1_a70_modal.png"))
    shutil.copy(os.path.join(OUT, "a16_1_a70_modal.png"),
                os.path.join(DEST, "a16_1_a70_modal.png"))
    page.evaluate("() => window.__w3d.zone.close()")


def phase_shelf(page):
    print("· 2) 퀸쿡존 아래 칸(조리대) 암웨이 퀸 탁상 액자 3개 — 2026-12-18 크게 이동")
    items = page.evaluate("() => window.__w3d.fix17.shelf()")
    print("   ", json.dumps(items, ensure_ascii=False))
    expect("아래 칸에 액자가 3개 있다", len(items) == 3, len(items))
    if len(items) != 3:
        return
    for i, ((src, tex), it) in enumerate(zip(SHELF_SRC, items)):
        expect("액자 %d 그림이 %s 다" % (i + 1, src.split("/")[-1]),
               it["src"] == src and it["tex"] == tex, (it["src"], it["tex"]))
        expect("액자 %d 를 누르면 그 사진이 열린다" % (i + 1),
               it["act"] == "planImage" and (it["actSrc"] or "").endswith(src.split("/")[-1]),
               (it["act"], it["actSrc"]))
        expect("액자 %d 가 아래 칸 조리대 위에 딱 앉아 있다" % (i + 1),
               abs(it["minY"] - COUNTER_TOP) <= .1, (it["minY"], round(COUNTER_TOP, 2)))
        expect("액자 %d 가 예전 선반 자리(≈%.2f)가 아니라 그 아래 칸에 있다" % (i + 1, OLD_SHELF_TOP),
               it["maxY"] < SHELF_BOTTOM - .05, (it["maxY"], round(SHELF_BOTTOM, 2)))
        expect("액자 %d 가 조리대 폭 안에 있다" % (i + 1),
               it["minX"] >= COUNTER_X[0] and it["maxX"] <= COUNTER_X[1], (it["minX"], it["maxX"]))
        expect("액자 %d 가 벽을 뚫지 않는다" % (i + 1),
               it["maxZ"] <= WALL_Z + .02, (it["maxZ"], round(WALL_Z, 2)))
        expect("액자 %d 가 예전보다 훨씬 크다" % (i + 1),
               it["h"] >= 1.5 and it["w"] >= 1.5, (it["w"], it["h"]))
    xs = [it["x"] for it in items]
    expect("세 액자가 왼쪽→오른쪽으로 나란히 있다", xs == sorted(xs), xs)
    for a, b in zip(items, items[1:]):
        expect("액자가 서로 겹치지 않는다", a["maxX"] <= b["minX"], (a["maxX"], b["minX"]))

    # 아래 칸(조리대) 앞에서 본 화면 — 선반 위~아래 칸이 함께 보이는 자리
    shot(page, "2_shelf_far", (-25.5, 4.4, 21.5), (-25.5, 2.9, 32.4))
    shot(page, "2_queen_wide", (-25.5, 2.2, 6.0), (-25.5, 3.2, 32.2))
    # 실제 플레이 카메라(플레이어를 도는 3인칭)로 가장 가까운 자리에서
    clear_popup(page)
    page.evaluate("() => window.__w3d.players.tp(-25.5, 29.4)")
    page.wait_for_timeout(250)
    page.evaluate("() => window.__w3d.players.setCam(Math.PI, .52, 9.5)")
    page.wait_for_timeout(1600)
    canvas_shot(page, "2_shelf_front")
    # 가까이서도 한 장(가운데 액자가 크게 보이게)
    shot(page, "2_shelf_close", (-25.5, 2.5, 29.9), (-25.5, 2.75, 32.4))
    resume(page)
    for i in range(3):
        page.evaluate("(i) => window.__w3d.fix17.openShelf(i)", i)
        page.wait_for_timeout(900)
        print("    모달", i + 1, json.dumps(sheet(page), ensure_ascii=False))
        clear_popup(page)
        page.screenshot(path=os.path.join(OUT, "a16_2_shelf_modal%d.png" % (i + 1)))
        shutil.copy(os.path.join(OUT, "a16_2_shelf_modal%d.png" % (i + 1)),
                    os.path.join(DEST, "a16_2_shelf_modal%d.png" % (i + 1)))
        page.evaluate("() => window.__w3d.zone.close()")
        page.wait_for_timeout(300)


def phase_zone(page):
    """퀸쿡존 시트가 그대로 열리는지(회귀)."""
    print("· 3) 존 시트 회귀 — 퀸쿡존 벽을 누르면 존 안내가 그대로 열린다")
    # 2026-12-18: 아래 칸으로 내려온 액자 3개(-28.26~-22.82)를 피해 왼쪽 벽면을 본다
    aim(page, (-29.4, 2.4, 14.0), (-29.4, 3.2, 33.0))
    hit = page.evaluate("""() => {const vp = window.__w3d.viewport().vp;
      const h = window.__w3d.players.pick(vp.w / 2, vp.h / 2);
      return h.hits.map(k => ({type: (k.act || {}).type || null,
        zone: (k.act || {}).zone || null}));}""")
    print("    화면 가운데", hit)
    expect("퀸쿡존 검은 벽을 누르면 존 시트가 잡힌다",
           bool(hit) and hit[0]["type"] == "zoneSheet" and hit[0]["zone"] == "queen", hit)
    reset_sheet(page)
    page.mouse.click(215, 430)
    page.wait_for_timeout(1100)
    got = sheet(page)
    print("    시트", json.dumps(got, ensure_ascii=False))
    expect("퀸쿡존 존 시트가 그대로 열린다(회귀 없음)",
           bool(got) and got["open"] and "퀸쿡" in (got["title"] or ""), got)
    page.evaluate("() => window.__w3d.zone.close()")
    resume(page)


PHASES = {"a70": phase_a70, "shelf": phase_shelf, "zone": phase_zone}


def main():
    want = sys.argv[2].split(",") if len(sys.argv) > 2 else list(PHASES)
    with sync_playwright() as p:
        for k in want:
            with_page(p, PHASES[k])
    print()
    if fails:
        print("실패 %d개:" % len(fails))
        for f in fails:
            print(" -", f)
        sys.exit(1)
    print("모두 통과 ✅")


main()
