"""2026-12-18 두 가지 — 화면과 API 에서 실제로 확인한다.

1. 것모닝존(카페) 인증사진 삭제
   - 카페 존 시트에서 사진을 올리면(+20 코인) 본인 사진에만 '🗑 삭제' 버튼이 보인다.
   - 버튼을 두 번 누르면(한 번은 '정말 지울까요?' 확인) 사진이 지워지고 목록·캐시가
     바로 갱신되며, 그 날 것모닝 사진이 하나도 남지 않으면 코인(+20)도 회수된다.
   - 남의 사진은 지울 수 없고(403), 것모닝(cafe) 사진이 아니면 지울 수 없다(400).
2. 퀸쿡존 액자 3개 — 한 줄 아래 칸(뒤쪽 조리대)으로 내려 더 크게
   - 세 액자가 조리대 위(월드 y≈1.63)에 앉아 있고, 선반 밑면 아래로 들어온다.
   - 예전보다 훨씬 크고(높이 1.5m 이상), 서로 겹치지 않으며, 누르면 그림이 크게 열린다.

실행: sh bench/fixes_1218.sh
결과: bench/results/f18_*.png · downloads/wezest-3d-1218/
"""
import base64
import io
import json
import os
import shutil
import sqlite3
import sys
import urllib.error
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5099"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
DEST = "/workspace/downloads/wezest-3d-1218"
DB_PATH = os.environ.get("W3D_TEST_DB", "/tmp/w3d_1218.db")
os.makedirs(OUT, exist_ok=True)
os.makedirs(DEST, exist_ok=True)

IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}
DESKTOP = {"viewport": {"width": 1100, "height": 760}, "device_scale_factor": 1}

ME = "정하연"
OTHER = "김파트너"
P = 3.141592653589793

# 퀸쿡존(공간 확대·오브젝트 확대 후) 좌표
S = 98 / 66
GROUP_X = -17.2 * S                 # -25.53 — 퀸쿡존 중심 x
GROUP_Z = 17.2 * S                  # +25.53 — 퀸쿡존 중심 z
COUNTER_TOP = 1.25 * 1.3            # 1.625 — 뒤쪽 조리대 윗면
SHELF_BOTTOM = 3.06 * 1.3           # 3.978 — 아래 선반 밑면
OLD_SHELF_TOP = 3.14 * 1.3          # 4.082 — 예전 액자가 앉아 있던 선반 윗면
WALL_Z = GROUP_Z + 5.525 * 1.3      # 32.71 — 검은 벽 앞면(로컬 x -5.525)
COUNTER_X = (GROUP_X - 4.6 * 1.3, GROUP_X + 4.6 * 1.3)   # 조리대 월드 x 범위
FRAME_CENTERS = [GROUP_X - 1.45 * 1.3, GROUP_X, GROUP_X + 1.45 * 1.3]

SHELF_SRC = [("/static/queen-crown-set.jpg", [1170, 1253]),
             ("/static/queen-ti-features.jpg", [800, 1023]),
             ("/static/queen-induction.jpg", [1170, 1098])]

fails = []


def expect(name, ok, detail=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  ← " + str(detail)) if detail else ""))
    if not ok:
        fails.append(name)


def today_kst():
    return datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d")


def make_photo(path, color, label):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (480, 360), color)
    d = ImageDraw.Draw(im)
    d.rectangle([60, 90, 420, 270], fill=(255, 255, 255))
    d.rectangle([80, 110, 400, 250], outline=(40, 40, 40), width=6)
    d.text((110, 160), label, fill=(30, 30, 30))
    im.save(path, quality=85)
    with open(path, "rb") as f:
        return "data:image/jpeg;base64," + base64.b64encode(f.read()).decode()


def http_json(path, payload=None):
    url = BASE + path
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if payload is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, {"raw": body}


def clear_popup(page):
    page.evaluate("() => {const n = document.getElementById('pushSheet'); if (n) n.remove();}")


def save_shot(page, name, copy=True):
    path = os.path.join(OUT, "f18_%s.png" % name)
    page.screenshot(path=path)
    if copy:
        shutil.copy(path, os.path.join(DEST, "f18_%s.png" % name))
    print("   [shot]", name)


def canvas_shot(page, name, copy=True):
    path = os.path.join(OUT, "f18_%s.png" % name)
    page.locator("#scene canvas").screenshot(path=path, timeout=60000)
    if copy:
        shutil.copy(path, os.path.join(DEST, "f18_%s.png" % name))
    print("   [shot]", name)


def aim(page, cam, look):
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


def screen_point(page, name, dy=0.0, index=None):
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
    page.evaluate("""() => {const t = document.getElementById('sheetTitle');
      if (t) t.textContent = '—';
      const b = document.getElementById('sheetBody'); if (b) b.innerHTML = '';
      const p = document.getElementById('pushSheet'); if (p) p.remove();
      const to = document.getElementById('toast'); if (to) to.style.display = 'none';}""")


def open_page(p, opts=None, tries=2):
    """앱을 열고 정하연으로 입장한다. (실패하면 한 번 더)"""
    opts = opts or IPHONE
    last = None
    for i in range(tries):
        b = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--no-sandbox"])
        try:
            page = b.new_context(**opts).new_page()
            page.on("pageerror", lambda e: print("   PAGEERROR", e))
            page.goto(BASE + "/?shot=1&manual=1", wait_until="load", timeout=120000)
            page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                                   timeout=120000)
            page.fill("#nameInput", ME)
            page.click("#enterBtn")
            page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
            page.wait_for_timeout(2400)
            clear_popup(page)
            # 아이폰 사파리 첫 터치 때 뜨는 '홈 화면에 추가' 알림 안내를 한 번 띄워 없앤다
            # (firstTap 안내가 이후 탭을 가로막지 않게).
            if (opts or IPHONE).get("has_touch"):
                try:
                    page.touchscreen.tap(20, 300)
                    page.wait_for_timeout(500)
                    page.evaluate("() => {const p = document.getElementById('pushSheet'); if (p) p.remove();}")
                    page.touchscreen.tap(20, 300)
                    page.wait_for_timeout(300)
                    clear_popup(page)
                except Exception as e:
                    print("   (push 안내 정리 건너뜀:", str(e).splitlines()[0], ")")
            page.evaluate("() => window.__w3d.players.hideMe(true)")
            page.evaluate("""() => {window.__w3d.scene.traverse(o => {if (o.isMesh &&
              o.userData && o.userData.act && o.userData.act.type === 'cheer') o.visible = false;});}""")
            page.on("close", lambda *_: None)
            return b, page
        except Exception as e:
            last = e
            print("   (다시 시도 %d/%d: %s)" % (i + 1, tries, str(e).splitlines()[0]))
            try:
                b.close()
            except Exception:
                pass
    raise last


def db_query(sql, args=()):
    con = sqlite3.connect(DB_PATH)
    try:
        cur = con.execute(sql, args)
        return cur.fetchall()
    finally:
        con.close()


def gm_list_html(page):
    return page.evaluate("() => {const e = document.getElementById('gmList'); return e ? e.innerHTML : '';}")


def open_cafe(page):
    page.evaluate("() => window.__w3d.zone.open('cafe')")
    page.wait_for_selector("#gmSubmit", timeout=15000)
    page.wait_for_timeout(600)


def phase_gm(p):
    print("· 1) 것모닝 인증사진 — 업로드 → 삭제 버튼 → 두 번 눌러 삭제")
    own1 = os.path.join(OUT, "gm_own1.jpg")
    data_own1 = make_photo(own1, (250, 232, 205), "GUT MORNING 1")
    other = os.path.join(OUT, "gm_other.jpg")
    data_other = make_photo(other, (200, 225, 240), "PARTNER")
    day = today_kst()

    b, page = open_page(p)
    try:
        open_cafe(page)
        coins0 = page.evaluate("() => window.__w3d.players.coins()")

        # 1) UI 로 본인 사진 올리기
        page.set_input_files("#gmFile", own1)
        page.wait_for_function("""() => {const pv = document.getElementById('gmPreview');
            return !!(pv && pv.src && pv.src.indexOf('data:image') === 0 && pv.style.display !== 'none');}""",
                               timeout=15000)
        page.fill("#gmMemo", "것모닝 1일차")
        page.click("#gmSubmit")
        page.wait_for_function("""() => {const e = document.getElementById('gmList');
            return !!(e && e.innerText.indexOf('정하연님') >= 0 && e.querySelector('[data-gm-del]'));}""",
                               timeout=15000)
        page.wait_for_timeout(400)
        coins1 = page.evaluate("() => window.__w3d.players.coins()")
        expect("사진을 올리면 것모닝 인증 코인 +20", coins1 == coins0 + 20, (coins0, coins1))
        st, z = http_json("/api/zones?zone=cafe")
        mine = [x for x in z.get("photos", []) if x["name"] == ME]
        expect("올린 사진이 /api/zones?zone=cafe 에 있다(캡션 포함)",
               st == 200 and len(mine) == 1 and mine[0]["caption"] == "것모닝 1일차",
               [{k: v for k, v in x.items() if k != "photo"} for x in mine])
        own_id = mine[0]["id"] if mine else -1
        rows = db_query("SELECT COUNT(*) FROM w3d_goodmorning WHERE name=? AND day=?", (ME, day))
        expect("올리면 그 날 것모닝 인증(w3d_goodmorning)이 남는다", rows[0][0] == 1, rows)

        # 2) 다른 사람 사진 하나 추가 (삭제 버튼이 본인 것에만 보이는지)
        st, r = http_json("/api/zone_photo", {"name": OTHER, "zone": "cafe",
                                              "photo": data_other, "caption": "파트너 것모닝"})
        expect("다른 사람 카페 사진 추가", st == 200 and r.get("ok"), r)
        page.evaluate("() => {window.__w3d.zone.close(); window.__w3d.zc.drop('zones:cafe');}")
        page.wait_for_timeout(300)
        open_cafe(page)
        page.wait_for_function("""() => {const e = document.getElementById('gmList');
            return !!(e && e.innerText.indexOf('김파트너님') >= 0 && e.querySelector('[data-gm-del]'));}""",
                               timeout=15000)
        del_ids = page.eval_on_selector_all("#gmList [data-gm-del]",
                                            "els => els.map(e => +e.dataset.gmDel)")
        expect("삭제 버튼은 본인 사진에만 보인다", del_ids == [own_id], (del_ids, own_id))
        figures = page.evaluate("""() => Array.from(document.querySelectorAll('#gmList figure')).map(f => ({
            name: f.querySelector('figcaption') ? f.querySelector('figcaption').innerText : '',
            del: !!f.querySelector('[data-gm-del]')}))""")
        other_fig = [f for f in figures if OTHER in f["name"]]
        expect("남의 사진에는 삭제 버튼이 없다",
               len(other_fig) == 1 and not other_fig[0]["del"], figures)
        page.wait_for_timeout(2800)          # 올린 직후 토스트가 사라진 뒤 찍는다
        save_shot(page, "gm_delete_sheet")

        # 3) 권한·존 검사 (API)
        st, r = http_json("/api/zone_photo_delete", {"name": OTHER, "id": own_id})
        expect("남의 이름으로는 못 지운다(403)", st == 403 and "내 사진만" in (r.get("error") or ""), (st, r))
        st, r = http_json("/api/zone_photo_delete", {"name": ME, "id": 999999})
        expect("없는 사진은 404", st == 404, (st, r))
        st, r = http_json("/api/zone_photo", {"name": ME, "zone": "queen",
                                              "photo": data_own1, "caption": "것모닝 아님"})
        qid = r.get("id")
        st, r = http_json("/api/zone_photo_delete", {"name": ME, "id": qid})
        expect("것모닝(cafe) 이외의 존 사진은 못 지운다(400)",
               st == 400 and "것모닝" in (r.get("error") or ""), (st, r))
        st, z = http_json("/api/zones?zone=cafe")
        expect("거부된 요청 뒤에도 본인 사진은 그대로 있다",
               any(x["id"] == own_id for x in z.get("photos", [])), z.get("photos"))

        # 4) 삭제 버튼: 첫 클릭은 확인, 두 번째 클릭에 지워진다
        coins_before = db_query("SELECT coins FROM w3d_profiles WHERE name=?", (ME,))[0][0]
        page.click("#gmList [data-gm-del='%d']" % own_id)
        page.wait_for_timeout(200)
        armed = page.evaluate("""() => {const b = document.querySelector('#gmList [data-gm-del]');
            return b ? {text: b.textContent, armed: b.dataset.armed} : null;}""")
        expect("첫 클릭은 '정말 지울까요?' 확인만 한다",
               bool(armed) and armed["armed"] == "1" and "정말" in armed["text"]
               and any(x["id"] == own_id for x in http_json("/api/zones?zone=cafe")[1]["photos"]),
               armed)
        page.click("#gmList [data-gm-del='%d']" % own_id)
        page.wait_for_function("""(id) => {const e = document.getElementById('gmList');
            return !!(e && !e.querySelector('[data-gm-del="' + id + '"]'));}""",
                               arg=int(own_id), timeout=15000)
        page.wait_for_timeout(1400)
        html = gm_list_html(page)
        expect("두 번째 클릭으로 내 사진이 목록에서 사라진다",
               "정하연님" not in html and "김파트너님" in html, html[:300])
        toast = page.evaluate("() => {const t = document.getElementById('toast'); return t ? t.textContent : '';}")
        expect("삭제 토스트에 코인 회수가 보인다", "것모닝 사진을 지웠어요" in toast and "회수" in toast, toast)
        coins2 = page.evaluate("() => window.__w3d.players.coins()")
        expect("그 날 마지막 것모닝 사진을 지우면 +20 코인을 회수한다",
               coins2 == coins_before - 20, (coins_before, coins2))
        badge = page.evaluate("() => document.getElementById('coinBadge').textContent")
        expect("화면 코인 배지도 바로 바뀐다", badge.strip() == "🪙 %d" % coins2, (badge, coins2))
        st, z = http_json("/api/zones?zone=cafe")
        ids = [x["id"] for x in z.get("photos", [])]
        expect("API 목록에서도 지워졌고 남의 사진은 남아 있다",
               own_id not in ids and len(ids) == 1, z.get("photos"))
        cache = page.evaluate("""() => {const d = window.__w3d.zc.get('zones:cafe');
            return d ? (d.photos || []).map(p => p.id) : null;}""")
        expect("클라이언트 캐시(zones:cafe)도 갱신됐다",
               cache is not None and own_id not in cache, cache)
        rows = db_query("SELECT COUNT(*) FROM w3d_goodmorning WHERE name=? AND day=?", (ME, day))
        expect("것모닝 인증 표시도 지워졌다", rows[0][0] == 0, rows)
        rows = db_query("SELECT COUNT(*) FROM w3d_coin_log WHERE name=? AND day=? AND reason='zone:cafe'",
                        (ME, day))
        expect("코인 지급 기록(zone:cafe)도 회수됐다", rows[0][0] == 0, rows)
        rows = db_query("SELECT COUNT(*) FROM w3d_zone_photos WHERE id=?", (own_id,))
        expect("사진 행이 DB 에서 지워졌다", rows[0][0] == 0, rows)
        st, r = http_json("/api/zone_photo_delete", {"name": ME, "id": own_id})
        expect("이미 지운 사진을 다시 지우면 404", st == 404, (st, r))
    finally:
        b.close()


def phase_gm_coin(p):
    print("· 2) 같은 날 것모닝 사진이 여러 장일 때 코인 회수 규칙 (API)")
    own = os.path.join(OUT, "gm_coin.jpg")
    data_own = make_photo(own, (245, 240, 220), "GUT MORNING COIN")
    day = today_kst()
    b, page = open_page(p)
    try:
        open_cafe(page)
        page.wait_for_timeout(500)
        coins0 = page.evaluate("() => window.__w3d.players.coins()")
        st, r1 = http_json("/api/zone_photo", {"name": ME, "zone": "cafe", "photo": data_own,
                                               "caption": "첫 번째"})
        expect("첫 사진: +20 코인", st == 200 and r1.get("earned") == 20, r1)
        st, r2 = http_json("/api/zone_photo", {"name": ME, "zone": "cafe", "photo": data_own,
                                               "caption": "두 번째"})
        expect("같은 날 두 번째 사진: 추가 코인 없음(0)", st == 200 and r2.get("earned") == 0, r2)
        a, c = r1["id"], r2["id"]
        st, d1 = http_json("/api/zone_photo_delete", {"name": ME, "id": a})
        expect("한 장만 지우면(다른 사진이 남으면) 코인 회수 없음(0)",
               st == 200 and d1.get("earned") == 0 and d1.get("coins") == coins0 + 20, d1)
        rows = db_query("SELECT COUNT(*) FROM w3d_goodmorning WHERE name=? AND day=?", (ME, day))
        expect("사진이 남아 있으면 것모닝 인증 표시도 남는다", rows[0][0] == 1, rows)
        st, d2 = http_json("/api/zone_photo_delete", {"name": ME, "id": c})
        expect("마지막 사진을 지우면 -20 회수·잔액 원복",
               st == 200 and d2.get("earned") == -20 and d2.get("coins") == coins0, d2)
        rows = db_query("SELECT COUNT(*) FROM w3d_goodmorning WHERE name=? AND day=?", (ME, day))
        expect("마지막 사진을 지우면 것모닝 인증 표시도 지워진다", rows[0][0] == 0, rows)
    finally:
        b.close()


def phase_queen(p):
    print("· 3) 퀸쿡존 액자 3개 — 한 줄 아래 칸(조리대)으로 내려 더 크게")
    b, page = open_page(p)
    try:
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
            expect("액자 %d 가 아래 칸 조리대 위에 앉아 있다" % (i + 1),
                   abs(it["minY"] - COUNTER_TOP) <= .1, (it["minY"], round(COUNTER_TOP, 2)))
            expect("액자 %d 가 예전 선반 자리(≈%.2f)가 아니라 한 줄 아래 칸에 있다" % (i + 1, OLD_SHELF_TOP),
                   it["maxY"] < SHELF_BOTTOM - .05 and it["maxY"] < 4.0, (it["maxY"], round(SHELF_BOTTOM, 2)))
            expect("액자 %d 윗부분이 선반 밑면에 안 파묻힌다" % (i + 1),
                   it["maxY"] <= SHELF_BOTTOM - .1, (it["maxY"], round(SHELF_BOTTOM, 2)))
            expect("액자 %d 가 예전(높이 ≈0.8m)보다 훨씬 크다" % (i + 1),
                   it["h"] >= 1.5 and it["w"] >= 1.5, (it["w"], it["h"]))
            expect("액자 %d 가 조리대 폭 안에 있다" % (i + 1),
                   it["minX"] >= COUNTER_X[0] and it["maxX"] <= COUNTER_X[1], (it["minX"], it["maxX"]))
            expect("액자 %d 가 벽을 뚫지 않는다" % (i + 1),
                   it["maxZ"] <= WALL_Z + .02, (it["maxZ"], round(WALL_Z, 2)))
            expect("액자 %d 가 벽 앞(조리대 위)에 있다" % (i + 1),
                   it["minZ"] <= WALL_Z - .05 and it["minZ"] >= COUNTER_TOP and it["z"] < WALL_Z - .3,
                   (it["minZ"], it["z"], round(WALL_Z, 2)))
            expect("액자 %d 가 가운데 열에 맞게 놓였다" % (i + 1),
                   abs(it["x"] - FRAME_CENTERS[i]) <= .15, (it["x"], round(FRAME_CENTERS[i], 2)))
        for a, b_ in zip(items, items[1:]):
            expect("액자가 서로 겹치지 않는다", a["maxX"] <= b_["minX"], (a["maxX"], b_["minX"]))

        # 실제 플레이 카메라(플레이어를 도는 3인칭)로 선반 앞에 섰을 때
        page.evaluate("() => window.__w3d.players.tp(-25.5, 29.4)")
        page.wait_for_timeout(250)
        page.evaluate("() => window.__w3d.players.setCam(Math.PI, .52, 9.5)")
        page.wait_for_timeout(1600)
        canvas_shot(page, "queen_low_game")
        page.evaluate("() => window.__w3d.players.setCam(Math.PI, .30, 9.5)")
        page.wait_for_timeout(1500)
        canvas_shot(page, "queen_low_game_low")

        # 가까이서 크게 (가운데 액자)
        shot_views = [
            ("queen_low_close", (-25.5, 2.5, 29.9), (-25.5, 2.75, 32.4)),
            ("queen_low_side", (-28.4, 2.5, 29.9), (-25.5, 2.75, 32.4)),
            ("queen_low_high", (-25.5, 4.4, 21.5), (-25.5, 2.9, 32.4)),
        ]
        for nm, cam, look in shot_views:
            aim(page, cam, look)
            canvas_shot(page, nm)

        # 가운데 액자를 실제로 눌러 크게 열어 본다(세로 화면에서는 가운데만 화면에 다 들어온다)
        aim(page, (-25.5, 2.4, 29.9), (-25.5, 2.75, 32.4))
        it = items[1]
        dy = (it["maxY"] + it["minY"]) / 2 - it["y"]
        at = screen_point(page, "queenShelfFrame", dy, 1)
        print("    액자 2 좌표", json.dumps(at, ensure_ascii=False))
        reset_sheet(page)
        page.mouse.click(at["x"], at["y"])
        page.wait_for_timeout(1100)
        got = sheet(page)
        print("    시트", json.dumps(got, ensure_ascii=False))
        expect("세로 화면에서 가운데 액자를 눌러 그림이 크게 열린다",
               bool(got) and got["open"] and (got["img"] or "").endswith("queen-ti-features.jpg")
               and got["w"] == 800, got)
        save_shot(page, "queen_low_modal")
        page.evaluate("() => window.__w3d.zone.close()")
        resume(page)
    finally:
        b.close()

    # 넓은 화면(가로) — 세 액자가 나란히 다 보이는 단체 사진 + 셋 다 실제로 눌러 본다
    b2, page2 = open_page(p, DESKTOP)
    try:
        aim(page2, (-25.5, 2.5, 27.9), (-25.5, 2.7, 32.4))
        canvas_shot(page2, "queen_low_wide")
        for i in range(3):
            aim(page2, (-25.5, 2.5, 27.9), (-25.5, 2.7, 32.4))
            it = items[i]
            dy = (it["maxY"] + it["minY"]) / 2 - it["y"]
            at = screen_point(page2, "queenShelfFrame", dy, i)
            print("    액자 %d 좌표" % (i + 1), json.dumps(at, ensure_ascii=False))
            src, tex = SHELF_SRC[i]
            if not at or "x" not in at or not at["on"]:
                expect("액자 %d 를 실제로 눌러 그림이 크게 열린다" % (i + 1), False, at)
                continue
            probe = pick_at(page2, at["x"], at["y"])
            print("    잡히는 것", probe[:2])
            reset_sheet(page2)
            page2.mouse.click(at["x"], at["y"])
            page2.wait_for_timeout(1100)
            got = sheet(page2)
            print("    시트", json.dumps(got, ensure_ascii=False))
            expect("액자 %d 를 실제로 눌러 그림이 크게 열린다" % (i + 1),
                   bool(got) and got["open"] and (got["img"] or "").endswith(src.split("/")[-1])
                   and got["w"] == tex[0], got)
            page2.evaluate("() => window.__w3d.zone.close()")
            page2.wait_for_timeout(400)
    finally:
        b2.close()


PHASES = {"gm": phase_gm, "coin": phase_gm_coin, "queen": phase_queen}


def main():
    want = sys.argv[2].split(",") if len(sys.argv) > 2 else list(PHASES)
    with sync_playwright() as p:
        for k in want:
            PHASES[k](p)
    print()
    if fails:
        print("실패 %d개:" % len(fails))
        for f in fails:
            print(" -", f)
        sys.exit(1)
    print("모두 통과 ✅")


main()
