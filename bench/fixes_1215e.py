"""2026-12-15 네 번째 묶음 — 화면에서 실제로 확인한다.

1. 안내원이 장애물 앞에서 부르르 떨지 않는다 (22초 시뮬레이션의 회전 반전 횟수)
2. 파이토카페 것모닝 레시피 이젤이 테이블·의자 앞쪽(광장 쪽)에 나와 있다
3. 3D 사진첩 게시판 겉면에 실제 사진이 그려진다 (+ 새 사진을 올리면 바로 갱신)
4. 퀸쿡존 A70 LONDON 액자가 걸려 있고 누르면 크게 열린다
   (2026-12-16 사용자 요청으로 액자를 퀸쿡존 오른쪽 '바깥' 남쪽 벽으로 옮기고 크게 걸었다.
    그 자리·크기·선반 위 탁상 액자 3개 검사는 bench/fixes_1216a.py 가 맡고,
    여기서는 "액자가 있고 눌러 크게 열린다"만 본다.)

소프트웨어 GL 에서 한 브라우저로 오래 돌리면 렌더러가 죽는 일이 있어,
단계마다 브라우저를 새로 열고(죽으면 한 번 다시) 확인한다.

실행: sh bench/fixes_1215e.sh
결과: bench/results/e16_*.png · downloads/wezest-3d-1215e/
"""
import base64
import json
import math
import os
import shutil
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5092"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
DEST = "/workspace/downloads/wezest-3d-1215e"
os.makedirs(OUT, exist_ok=True)
os.makedirs(DEST, exist_ok=True)

IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}

S = 98 / 66          # SPREAD — 코드 좌표 → 월드 좌표
P = math.pi
HERE = os.path.dirname(os.path.abspath(__file__))

fails = []


def expect(name, ok, detail=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  ← " + str(detail)) if detail else ""))
    if not ok:
        fails.append(name)


def data_url(path):
    with open(os.path.join(HERE, "..", path), "rb") as f:
        return "data:image/jpeg;base64," + base64.b64encode(f.read()).decode()


def extra_photo():
    """겉면 갱신 확인용 — 앞의 세 장과 겹치지 않는 사진(줄무늬)을 하나 만든다."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (480, 360), (120, 170, 210))
    d = ImageDraw.Draw(im)
    for i in range(0, 480, 40):
        d.rectangle([i, 0, i + 20, 360], fill=(230, 240, 250))
    d.rectangle([150, 120, 330, 240], fill=(240, 180, 90))
    path = os.path.join(OUT, "extra_photo.jpg")
    im.save(path, quality=82)
    with open(path, "rb") as f:
        return "data:image/jpeg;base64," + base64.b64encode(f.read()).decode()


def clear_popup(page):
    page.evaluate("() => {const n = document.getElementById('pushSheet'); if (n) n.remove();}")


def shot(page, name, pos, yaw, pitch, dist):
    """플레이어를 옮기고 그 사람을 도는 게임 카메라로 찍는다(소프트웨어 GL 에서 확실히 갱신됨)."""
    clear_popup(page)
    page.evaluate("([x, z]) => window.__w3d.players.tp(x, z)", [pos[0], pos[1]])
    page.wait_for_timeout(240)
    page.evaluate("([y, p, d]) => window.__w3d.players.setCam(y, p, d)", [yaw, pitch, dist])
    page.wait_for_timeout(1500)
    path = os.path.join(OUT, "e16_%s.png" % name)
    page.locator("#scene canvas").screenshot(path=path, timeout=60000)
    shutil.copy(path, os.path.join(DEST, "e16_%s.png" % name))
    print("   [shot]", name)


def obj_point(page, name):
    """씬에서 이름으로 찾은 물체의 월드 바운딩박스 가운데가 화면 어디인지(누를 좌표)."""
    return page.evaluate("""(nm) => {const b = window.__w3d; let f = null;
      b.scene.traverse(o => {if (o.name === nm) f = o;});
      if (!f) return null;
      f.updateWorldMatrix(true, true);
      const tmp = b.camera.position.clone();
      let lo = null, hi = null;
      f.traverse(o => {if (!o.isMesh || !o.geometry) return;
        const g = o.geometry;
        if (!g.boundingBox) g.computeBoundingBox();
        const mn = g.boundingBox.min, mx = g.boundingBox.max;
        for (const c of [[mn.x, mn.y, mn.z], [mx.x, mx.y, mx.z],
                         [mn.x, mx.y, mn.z], [mx.x, mn.y, mx.z]]) {
          const q = tmp.clone().set(c[0], c[1], c[2]).applyMatrix4(o.matrixWorld);
          if (!lo) {lo = q.clone(); hi = q.clone();}
          else {lo.x = Math.min(lo.x, q.x); lo.y = Math.min(lo.y, q.y); lo.z = Math.min(lo.z, q.z);
                hi.x = Math.max(hi.x, q.x); hi.y = Math.max(hi.y, q.y); hi.z = Math.max(hi.z, q.z);}
        }});
      if (!lo) return null;
      const v = tmp.clone().set((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, (lo.z + hi.z) / 2);
      v.project(b.camera);
      const vp = b.viewport().vp;
      return {x: Math.round((v.x * .5 + .5) * vp.w), y: Math.round((-v.y * .5 + .5) * vp.h),
              on: Math.abs(v.x) < .96 && Math.abs(v.y) < .96};}""", name)


def pick_at(page, x, y):
    return page.evaluate("""([x, y]) => {const h = window.__w3d.players.pick(x, y);
      return h.hits.map(k => ({d: k.d, type: (k.act || {}).type || null,
        src: (k.act || {}).src || null}));}""", [x, y])


def tap_object(page, name, tries=5):
    """이름으로 찾은 물체를 화면에서 실제로 누른다(앱의 탭 처리 그대로).

    안내원이 앞을 지나가면 그 몸이 먼저 잡히므로, 물체가 맨 앞에 잡힐 때까지 몇 번 해 본다."""
    for i in range(tries):
        at = obj_point(page, name)
        if not at or not at["on"]:
            page.wait_for_timeout(700)
            continue
        probe = pick_at(page, at["x"], at["y"])
        if probe and probe[0]["type"] == "planImage":
            page.mouse.click(at["x"], at["y"])
            page.wait_for_timeout(900)
            sheet = page.evaluate("""() => {const t = document.getElementById('sheetTitle');
              const im = document.querySelector('#sheetBody img');
              return {title: t ? t.textContent : null,
                      img: im ? im.getAttribute('src') : null,
                      w: im ? im.naturalWidth : 0};}""")
            page.evaluate("() => window.__w3d.zone.close()")
            page.wait_for_timeout(250)
            return at, probe, sheet
        print("    (가려져 있음, 다시)", at, probe[:2])
        page.wait_for_timeout(800)
    return None, None, None


def hit_center(page):
    """화면 가운데를 눌렀을 때 잡히는 것.

    players.pick 은 누른 물체의 act 를 그대로 돌려주는데, 의자(seat)의 act 안에는
    THREE.Group 이 들어 있어 그대로 JSON 으로 넘기면 브라우저가 메모리로 죽는다.
    그래서 여기서는 act 의 종류(type)·주소만 뽑아 온다."""
    return page.evaluate("""() => {const vp = window.__w3d.viewport().vp;
      const h = window.__w3d.players.pick(vp.w / 2, vp.h / 2);
      return {hits: h.hits.map(x => ({d: x.d,
        type: (x.act || {}).type || null, src: (x.act || {}).src || null,
        zone: (x.act || {}).zone || null}))};}""")


def with_page(p, fn, tries=2):
    """브라우저를 새로 열어 fn(page) 을 돌린다. 렌더러가 죽으면 한 번 더."""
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
            page.wait_for_timeout(2400)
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


def phase_npc(page):
    print("· 1) 안내원 — 장애물 앞에서 떨지 않는지 (22초)")
    jit = page.evaluate("() => window.__w3d.fix16.jitter(22)")
    print("   ", json.dumps(jit, ensure_ascii=False))
    fast = sum(n["fast"] for n in jit["npcs"])
    expect("22초 동안 제자리에서 부르르 떠는 회전(0.35초 안 연속 반전)이 없다",
           fast <= 2, [(n["name"], n["fast"], n["rev"]) for n in jit["npcs"]])
    expect("방향을 바꾸는 일도 드물다(각 30회 이하)", max(n["rev"] for n in jit["npcs"]) <= 30,
           [(n["name"], n["rev"]) for n in jit["npcs"]])
    expect("한 프레임 회전이 부드럽다(0.22rad 이하)",
           all(n["maxStep"] <= 0.22 for n in jit["npcs"]),
           [(n["name"], n["maxStep"]) for n in jit["npcs"]])
    expect("안내원 모두 실제로 이동한다(3m 이상)",
           all(n["dist"] >= 3 for n in jit["npcs"]),
           [(n["name"], n["dist"]) for n in jit["npcs"]])
    expect("사물에 박힌 프레임이 없다", all(n["bad"] == 0 for n in jit["npcs"]),
           [(n["name"], n["bad"]) for n in jit["npcs"]])
    more = page.evaluate("() => window.__w3d.fix16.jitter(6)")
    pairs = page.evaluate("() => window.__w3d.fix4.pairs()")
    mind = min(x["d"] for x in pairs)
    expect("안내원끼리 1.2m 이상 떨어져 있다", mind >= 1.2, (round(mind, 2), pairs))
    print("   6초 추가:", json.dumps(more, ensure_ascii=False))
    page.evaluate("""() => {window.__w3d.scene.traverse(o => {if (o.isMesh &&
      o.userData && o.userData.act && o.userData.act.type === 'cheer') o.visible = true;});}""")
    # 안내원 한 명을 화면에 담는다 — 그 사람 앞에 서서 그 사람을 넘어보게 카메라를 돌린다.
    page.evaluate("""() => {window.__w3d.scene.traverse(o => {if (o.isMesh &&
      o.userData && o.userData.act && o.userData.act.type === 'cheer') o.visible = true;});}""")

    def aim_at_npc(offset):
        return page.evaluate("""(off) => {const b = window.__w3d, gs = [];
      b.scene.traverse(o => {if (o.isMesh && o.userData && o.userData.act &&
        o.userData.act.type === 'cheer') {
        let g = o; while (g.parent && g.parent !== b.scene) g = g.parent;
        if (gs.indexOf(g) < 0) gs.push(g);}});
      if (!gs.length) return null;
      const n = gs[0].position;
      const px = n.x + off[0], pz = n.z + off[1];
      b.players.tp(px, pz);
      b.players.setCam(Math.atan2(px - n.x, pz - n.z), .22, 6.5);
      return {npc: [+n.x.toFixed(2), +n.z.toFixed(2)], player: [+px.toFixed(2), +pz.toFixed(2)]};}""",
                            offset)

    info = aim_at_npc((2.6, 1.2))
    print("   안내원 화면", info)
    page.wait_for_timeout(1800)
    for name in ("1_npc_a", "1_npc_b"):
        clear_popup(page)
        page.locator("#scene canvas").screenshot(path=os.path.join(OUT, "e16_%s.png" % name),
                                                timeout=60000)
        shutil.copy(os.path.join(OUT, "e16_%s.png" % name),
                    os.path.join(DEST, "e16_%s.png" % name))
        print("   [shot]", name)
        page.evaluate("() => window.__w3d.fix16.jitter(3)")
        page.wait_for_timeout(1200)
    page.evaluate("() => window.__w3d.players.hideMe(true)")


def phase_cafe(page):
    print("· 2) 파이토카페 것모닝 레시피 이젤")
    ez = page.evaluate("() => window.__w3d.fix16.easel()")
    print("   ", json.dumps(ez, ensure_ascii=False))
    t1, t2 = -20.4 * S, -15.6 * S
    expect("이젤이 두 테이블 사이에 있다", bool(ez) and t1 < ez["x"] < t2, ez)
    expect("이젤이 테이블·의자보다 광장 쪽(z가 큼)에 있다",
           bool(ez) and ez["z"] > -16.35 * S + 1.5, (ez and ez["z"], -16.35 * S))
    expect("이젤이 통행로 끝(-13.0)보다 안쪽에 있다", bool(ez) and ez["z"] < -13.0 * S, ez and ez["z"])
    expect("이젤 그림이 것모닝 레시피(1170×1460)다",
           bool(ez) and [1170, 1460] in ez["texs"], ez and ez["texs"])
    expect("이젤을 누르면 그림이 크게 열린다(planImage)",
           bool(ez) and ez["act"] == "planImage", ez and ez["act"])
    page.evaluate("([x, z]) => window.__w3d.players.tp(x, z)", [-18.0 * S, -12.4 * S])
    page.wait_for_timeout(250)
    page.evaluate("() => window.__w3d.players.setCam(0, .20, 7.0)")
    page.wait_for_timeout(1500)
    at, probe, sheet = tap_object(page, "cafeRecipeEasel")
    print("    이젤 좌표", at, "잡히는 것", (probe or [])[:2], "시트", sheet)
    expect("광장에서 이젤을 실제로 눌러 레시피가 크게 열린다",
           bool(sheet) and "gut-morning-recipe" in (sheet["img"] or ""), sheet)
    shot(page, "2_cafe_easel", (-18.0 * S, -12.6 * S), 0, .22, 8.0)
    shot(page, "2_cafe_wide", (-18.0 * S, -8.0 * S), 0, .34, 11.0)


def phase_album(page):
    print("· 3) 3D 사진첩 게시판 겉면")
    photos = [data_url("static/derma-care-plan.jpg"),
              data_url("static/gut-morning-recipe.jpg"),
              data_url("static/amway-a70-london.jpg")]
    made = []
    for i, ph in enumerate(photos):
        r = page.evaluate("""async ([ph, cap]) => (await (await fetch('/api/album',
          {method:'POST',headers:{'Content-Type':'application/json'},
           body:JSON.stringify({name:'정하연',photo:ph,caption:cap})})).json())""",
                          [ph, "겉면 확인용 %d" % (i + 1)])
        if r.get("ok"):
            made.append(r["photo"]["id"])
    print("   올린 사진 id", made)
    page.evaluate("() => window.__w3d.fix16.albumRefresh()")
    page.wait_for_timeout(2500)
    alb = page.evaluate("() => window.__w3d.fix16.album()")
    cells = page.evaluate("() => window.__w3d.fix16.albumCells()")
    print("   ", alb, cells)
    expect("게시판 겉면에 사진 3장이 그려졌다", alb["shown"] >= 3, alb)
    expect("사진 칸이 색·결을 담고 있다(빈 칸이 아니다)",
           sum(1 for c in cells if c["detail"] > 12) >= 3, cells)
    shot(page, "3_album_board", (12.9 * S, 16.8 * S), P, .26, 12.0)
    # 새 사진을 하나 더 올리면 겉면도 바로 새로 그려지는지
    r = page.evaluate("""async (ph) => (await (await fetch('/api/album',
      {method:'POST',headers:{'Content-Type':'application/json'},
       body:JSON.stringify({name:'정하연',photo:ph,caption:'새 사진'})})).json())""",
                      extra_photo())
    if r.get("ok"):
        made.append(r["photo"]["id"])
    before = alb["shown"]
    page.evaluate("() => window.__w3d.fix16.albumRefresh()")
    page.wait_for_timeout(2200)
    alb2 = page.evaluate("() => window.__w3d.fix16.album()")
    expect("사진을 더 올리면 겉면이 다시 그려진다", alb2["shown"] > before, (before, alb2))
    shot(page, "3_album_board_more", (12.9 * S, 16.8 * S), P, .26, 12.0)
    if made:
        page.evaluate("""async (id) => (await fetch('/api/album_delete',
          {method:'POST',headers:{'Content-Type':'application/json'},
           body:JSON.stringify({name:'정하연',id:id})})).json()""", made[-1])
        page.evaluate("() => window.__w3d.fix16.albumRefresh()")
        page.wait_for_timeout(2000)
        alb3 = page.evaluate("() => window.__w3d.fix16.album()")
        expect("사진을 지우면 겉면도 줄어든다", alb3["shown"] < alb2["shown"], (alb2, alb3))
    for pid in made:
        page.evaluate("""async (id) => (await fetch('/api/album_delete',
          {method:'POST',headers:{'Content-Type':'application/json'},
           body:JSON.stringify({name:'정하연',id:id})})).json()""", pid)
    page.evaluate("() => window.__w3d.fix16.albumRefresh()")
    page.wait_for_timeout(1200)


def phase_queen_check(page):
    print("· 4) 퀸쿡존 오른쪽 벽 A70 액자")
    qf = page.evaluate("() => window.__w3d.fix16.queenFrame()")
    print("   ", json.dumps(qf, ensure_ascii=False))
    expect("퀸쿡존에 A70 액자가 있다", bool(qf) and qf["meshes"] >= 5, qf)
    expect("액자 그림이 A70 LONDON(1170×1489)이다",
           bool(qf) and qf["tex"] == [1170, 1489], qf and qf["tex"])
    expect("액자가 퀸쿡존 오른쪽 바깥 남쪽 벽에 붙어 있다",
           bool(qf) and qf["z"] > 31.9 and qf["x"] < -31.6, qf)
    expect("액자가 독서존(소파·책장 x -38.8 바깥)과 겹치지 않는다",
           bool(qf) and qf["x"] > -38.8, qf)
    expect("액자가 크게 걸려 있다(높이 3.5m 이상)",
           bool(qf) and qf["h"] >= 3.5, qf and qf["h"])
    expect("액자는 같은 존 시트 탭에 묻히지 않고 그림 크게 보기를 연다",
           bool(qf) and qf["act"] == "planImage", qf and qf["act"])
    # 액자가 화면에 보이고, 앞을 가리는 냄비·아일랜드에 막히지 않는 자리를 골라
    # 그 자리를 실제로 누른다(앱의 탭 처리 그대로).
    def frame_point():
        return page.evaluate("""() => {const b = window.__w3d; let f = null;
          b.scene.traverse(o => {if (o.name === 'queenA70Frame') f = o;});
          if (!f) return null;
          const v = b.camera.position.clone().setFromMatrixPosition(f.matrixWorld);
          v.project(b.camera);
          const vp = b.viewport().vp;
          return {x: Math.round((v.x * .5 + .5) * vp.w), y: Math.round((-v.y * .5 + .5) * vp.h),
                  on: Math.abs(v.x) < .96 && Math.abs(v.y) < .96};}""")

    def pick_at(x, y):
        return page.evaluate("""([x, y]) => {const h = window.__w3d.players.pick(x, y);
          return h.hits.map(k => ({d: k.d, type: (k.act || {}).type || null,
            src: (k.act || {}).src || null}));}""", [x, y])

    tapped = False
    for pos, cam in [((-35.1, 18.0), (3.1416, .28, 9.0)),
                     ((-35.1, 12.0), (3.1416, .46, 11.0)),
                     ((-35.1, 22.0), (3.1416, .10, 7.0))]:
        page.evaluate("([x, z]) => window.__w3d.players.tp(x, z)", list(pos))
        page.wait_for_timeout(250)
        page.evaluate("([y, p2, d]) => window.__w3d.players.setCam(y, p2, d)", list(cam))
        page.wait_for_timeout(1500)
        at = frame_point()
        if not at or not at["on"]:
            print("    (액자가 화면 밖)", pos, cam, at)
            continue
        probe = pick_at(at["x"], at["y"])
        print("    액자 좌표", at, "잡히는 것", probe[:2])
        if not probe or probe[0]["type"] != "planImage":
            continue
        page.mouse.click(at["x"], at["y"])
        page.wait_for_timeout(900)
        sheet = page.evaluate("""() => {const t = document.getElementById('sheetTitle');
          const i = document.querySelector('#sheetBody img');
          return {title: t ? t.textContent : null, img: i ? i.getAttribute('src') : null,
                  w: i ? i.naturalWidth : 0};}""")
        print("    탭 뒤 시트", sheet)
        expect("퀸쿡 정면에서 액자를 실제로 눌러 크게 열린다",
               "amway-a70-london" in (sheet["img"] or "") and sheet["w"] == 1170, sheet)
        tapped = True
        page.evaluate("() => window.__w3d.zone.close()")
        page.wait_for_timeout(300)
        break
    if not tapped:
        expect("퀸쿡 정면에서 액자를 실제로 눌러 크게 열린다", False, "누를 자리를 못 찾음")
        page.evaluate("() => window.__w3d.zone.close()")
        page.wait_for_timeout(300)


def phase_queen_shots(page):
    shot(page, "4_queen_front", (-35.1, 18.0), P, .22, 9.0)
    shot(page, "4_queen_right", (-35.1, 22.0), P, .12, 7.0)
    shot(page, "4_queen_wide", (-24.0, 12.0), P, .26, 11.0)
    page.evaluate("() => window.__w3d.fix16.openA70()")
    page.wait_for_timeout(900)
    img = page.evaluate("""() => {const i = document.querySelector('#sheetBody img');
      return i ? {src: i.getAttribute('src'), w: i.naturalWidth, h: i.naturalHeight} : null;}""")
    expect("액자를 누르면 A70 그림이 크게 열린다",
           bool(img) and img["w"] == 1170 and "amway-a70-london" in (img["src"] or ""), img)
    clear_popup(page)
    page.screenshot(path=os.path.join(OUT, "e16_4_modal.png"))
    shutil.copy(os.path.join(OUT, "e16_4_modal.png"), os.path.join(DEST, "e16_4_modal.png"))
    page.evaluate("() => window.__w3d.zone.close()")


PHASES = {"npc": phase_npc, "cafe": phase_cafe, "album": phase_album,
          "qcheck": phase_queen_check, "qshot": phase_queen_shots}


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
