"""2026-12-15 요청 5가지 점검 (헤드리스 크롬, 아이폰 크기).

  1. 올라온 약속을 누구나 지울 수 있다 (약속 게시판 + 각 존 시트) — 서버 403 제한 제거 확인
  2. 더보기 메뉴에서 '10코어 판'·'약속'·'한마디' 버튼이 빠졌다 (HUD 한마디는 살아 있다)
  3. 10코어 판 → '📰 오늘의 10코어 피드에 공유하기' 로 기록을 피드에 올리고 피드로 이어진다
  4. 퀸쿡존 — 앉으면 책상 위 실제 냄비의 뚜껑이 열리고 김·국물이 보이며 국자로 휘젓는다
  5. 더마 아키텍트존 — 침대 대신 의자 + 화장대 + 아치 거울, 앉으면 거울을 마주 보고 타이머

실행: sh bench/ui_1215.sh
"""
import base64
import json
import os
import sys
import time
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5075"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)
STAMP = str(int(time.time()))[-6:]
NAME = "점검이" + STAMP
OTHER = "약속주인" + STAMP
FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


def post(path, payload):
    req = urllib.request.Request(BASE + path, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=40) as r:
        return json.load(r)


def sessions(zone="all"):
    return get("/api/zones?zone=" + zone).get("sessions", [])


IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 2,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}

CAPTURE = """() => {
  const b = window.__w3d;
  b.renderer.render(b.scene, b.camera);
  return b.renderer.domElement.toDataURL("image/jpeg", .88);
}"""


def canvas_shot(page, name):
    try:
        url = page.evaluate(CAPTURE)
        if url and len(url) > 5000:
            data = base64.b64decode(url.split(",")[1])
            open(os.path.join(OUT, name + ".jpg"), "wb").write(data)
            print("    canvas → bench/results/%s.jpg" % name)
    except Exception as exc:
        print("    canvas capture skip:", exc)


def enter(ctx, name):
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    page.on("console", lambda m: errs.append("console:" + m.text)
            if m.type == "error" else None)
    page.goto(BASE + "/?manual=1", wait_until="load", timeout=120000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                           timeout=120000)
    page.fill("#nameInput", name)
    page.click("#enterBtn")
    page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
    page.wait_for_timeout(1200)
    return page, errs


def main():
    # 남이 올린 약속 하나를 미리 만들어 둔다 (내가 지울 수 있는지 확인용)
    srv = post("/api/zone_session", {"name": OTHER, "zone": "queen",
                                     "time": "오늘 밤 9시", "title": "같이 수육 끓이기 🍳"})
    other_id = srv["session"]["id"]
    print("  다른 사람 약속 id:", other_id)

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--no-sandbox"])
        ctx = browser.new_context(**IPHONE)
        ctx.add_init_script("""
          Object.defineProperty(document,'hidden',{get:()=>false});
          Object.defineProperty(document,'visibilityState',{get:()=>'visible'});
        """)
        page, errs = enter(ctx, NAME)
        expect("입장 후 콘솔 오류 0건", not errs, errs[:4])

        print("== 2) 더보기 메뉴에서 3개 버튼 빠짐 ==")
        gone = page.evaluate("""() => ({
          stamp: !!document.getElementById('stampBtn'),
          promise: !!document.getElementById('promiseBtn'),
          talk: !!document.getElementById('talkBtn'),
          labels: [...document.querySelectorAll('#menuList button')].map(b => b.textContent.trim())})""")
        expect("'📋 10코어 판' 버튼 없음", gone["stamp"] is False, gone)
        expect("'🤝 약속' 버튼 없음", gone["promise"] is False, gone)
        expect("'💬 한마디' 버튼 없음", gone["talk"] is False, gone)
        expect("남은 메뉴: 피드·사진·순위·옷장·BGM·이름",
               all(any(k in t for t in gone["labels"])
                   for k in ("피드", "사진", "순위", "옷장", "BGM")), gone["labels"])
        page.evaluate("() => document.getElementById('moreBtn').click()")
        page.wait_for_timeout(500)
        page.screenshot(path=os.path.join(OUT, "b_more_menu.png"))
        page.evaluate("() => document.getElementById('menu').classList.remove('open')")

        # HUD 하단 '한마디' 는 그대로 살아 있어야 한다
        page.evaluate("() => window.__w3d.zone.talk()")
        page.wait_for_function(
            "() => document.getElementById('modalScrim').classList.contains('open')",
            timeout=8000)
        expect("HUD/함수로 여는 한마디 모달은 살아 있음",
               "한마디" in page.inner_text("#modalTitle"))
        page.evaluate("() => document.getElementById('modalCancel').click()")
        page.wait_for_timeout(300)

        print("== 1) 올라온 약속 지우기 (남의 약속도) ==")
        page.evaluate("() => window.__w3d.zone.promise()")
        page.wait_for_timeout(900)
        rows = page.evaluate("""() => [...document.querySelectorAll('#pmList [data-del]')]
            .map(b => ({id: +b.dataset.del, label: b.textContent.trim()}))""")
        mine_row = [r for r in rows if r["id"] == other_id]
        expect("남이 올린 약속에도 🗑 지우기 버튼이 보인다", bool(mine_row), rows)
        page.evaluate("""(id) => {
          const b = document.querySelector('#pmList [data-del="' + id + '"]');
          b.click();
        }""", other_id)
        page.wait_for_timeout(250)
        armed = page.evaluate("""(id) => document.querySelector('#pmList [data-del="' + id + '"]')
            .textContent.trim()""", other_id)
        expect("한 번 누르면 2단계 확인 문구", armed.startswith("정말 지울까요"), armed)
        page.screenshot(path=os.path.join(OUT, "a_promise_delete.png"))
        page.evaluate("""(id) => document.querySelector('#pmList [data-del="' + id + '"]').click()""",
                      other_id)
        page.wait_for_timeout(1200)
        left = [s for s in sessions() if s["id"] == other_id]
        expect("두 번째 누르면 실제로 지워진다(남의 약속)", left == [], left)
        expect("시트 목록에서도 사라진다",
               not page.evaluate("""(id) => !!document.querySelector('#pmList [data-del="' + id + '"]')""",
                                 other_id))

        # 각 존 시트에서도 그 존의 약속을 보고 지울 수 있다
        srv2 = post("/api/zone_session", {"name": OTHER, "zone": "cafe",
                                          "time": "내일 아침 7시", "title": "것모닝 같이 ☕"})
        srv2_id = srv2["session"]["id"]
        page.evaluate("() => window.__w3d.zone.open('cafe')")
        page.wait_for_timeout(1200)
        zrows = page.evaluate("""() => [...document.querySelectorAll('#zonePmList [data-zp-del]')]
            .map(b => +b.dataset.zpDel)""")
        expect("존 시트 안에 그 존의 약속이 보인다", srv2_id in zrows, zrows)
        page.evaluate("""(id) => document.querySelector('#zonePmList [data-zp-del="' + id + '"]').click()""",
                      srv2_id)
        page.wait_for_timeout(200)
        page.evaluate("""(id) => document.querySelector('#zonePmList [data-zp-del="' + id + '"]').click()""",
                      srv2_id)
        page.wait_for_timeout(1200)
        expect("존 시트에서도 지워진다",
               [s for s in sessions("cafe") if s["id"] == srv2_id] == [])
        page.evaluate("() => window.__w3d.zone.close()")

        print("== 3) 10코어 판 → 피드 공유 ==")
        page.evaluate("""() => {
          window.__w3d.zone.stamp();
        }""")
        page.wait_for_timeout(600)
        has_btn = page.evaluate("() => !!document.getElementById('coreShareBtn')")
        expect("도장판에 '📰 오늘의 10코어 피드에 공유하기' 버튼", has_btn)
        page.screenshot(path=os.path.join(OUT, "c_stamp_share_btn.png"))
        # 도장 2개 체크 + 메모 하나
        page.evaluate("""() => {
          document.querySelector('#sheetBody [data-row="book"] .chk').click();
        }""")
        page.wait_for_timeout(900)
        page.evaluate("""() => {
          document.querySelector('#sheetBody [data-row="meeting"] .chk').click();
        }""")
        page.wait_for_timeout(1200)
        page.evaluate("""() => {
          document.querySelector('#sheetBody [data-row="book"] .memo-btn').click();
          document.getElementById('memoText').value = '오늘 30쪽 읽음';
          document.getElementById('memoSave').click();
        }""")
        page.wait_for_timeout(1200)
        page.evaluate("() => document.getElementById('coreShareBtn').click()")
        page.wait_for_timeout(700)
        preview = page.inner_text("#coreSharePreview")
        print("    미리 채워진 요약:", repr(preview))
        expect("공유 시트가 열리고 요약이 미리 채워진다",
               "오늘의 10코어 2/10" in preview and "책 읽기" in preview, preview)
        expect("적어둔 메모도 요약に入る", "30쪽" in preview, preview)
        page.screenshot(path=os.path.join(OUT, "c_share_sheet.png"))
        note = "오늘도 하나씩 채워요"
        page.fill("#coreShareNote", note)
        page.wait_for_timeout(200)
        expect("한 줄 소감이 미리보기에 붙는다", note in page.inner_text("#coreSharePreview"))
        page.evaluate("() => document.getElementById('coreShareGo').click()")
        page.wait_for_timeout(2000)
        titles = page.inner_text("#sheetTitle")
        expect("올린 뒤 피드 화면으로 이어진다", "피드" in titles, titles)
        feed = get("/api/feed")["posts"]
        hit = [x for x in feed if x["name"] == NAME and "오늘의 10코어" in (x["text"] or "")]
        expect("서버 피드에 10코어 요약이 올라갔다", bool(hit), feed[:1])
        if hit:
            print("    올라간 글:", repr(hit[0]["text"]))
            expect("1개만 체크해도 공유된다(2/10)", "2/10" in hit[0]["text"], hit[0]["text"])
            expect("메모·소감까지 함께", "30쪽" in hit[0]["text"] and note in hit[0]["text"])
        page.screenshot(path=os.path.join(OUT, "c_feed_after_share.png"))
        page.evaluate("() => window.__w3d.zone.close()")

        print("== 4) 퀸쿡존 — 책상 위 냄비 뚜껑 열고 요리 ==")
        seats = page.evaluate("() => window.__w3d.seat.list()")
        q = [s for s in seats if s["zone"] == "퀸쿡존"]
        print("    퀸쿡 자리", [(s["i"], s["x"], s["z"], s["pot"]) for s in q])
        expect("퀸쿡 스툴 6개가 각각 책상 냄비와 연결됨",
               len(q) == 6 and all(s["pot"] for s in q), q)
        page.evaluate("(i) => window.__w3d.seat.sit(i)", q[0]["i"])
        page.wait_for_timeout(1400)
        m = page.evaluate("() => window.__w3d.players.mine()")
        expect("앉으면 요리 상태(cook)", m and m["cook"] is True, m)
        near = page.evaluate("() => window.__w3d.queen.nearest()")
        pots = {p["key"]: p for p in page.evaluate("() => window.__w3d.queen.pots()")}
        pot = pots.get(near)
        print("    앞 냄비:", near, pot)
        expect("내 앞 책상 냄비의 뚜껑이 열린다(open>0.5)", pot and pot["open"] > 0.5, pot)
        expect("뚜껑이 들려 냄비 옆(책상)에 내려놓인다",
               pot and pot["lidY"] < 0.30 and pot["lidZ"] > 0.6, pot)
        expect("뚜껑이 열린 냄비에 국물·김이 보인다",
               pot and pot["soup"] is True and pot["steam"] is True, pot)
        closed = [k for k, v in pots.items() if k != near and v["open"] > 0.2]
        expect("다른 자리 냄비는 닫힌 채", closed == [], closed)
        page.evaluate("() => { window.__w3d.players.focus();"
                      " window.__w3d.players.setCam(2.35, .30, 4.4); }")
        page.wait_for_timeout(1500)
        canvas_shot(page, "d_queen_cook")
        page.screenshot(path=os.path.join(OUT, "d_queen_cook_screen.png"))
        page.evaluate("() => window.__w3d.seat.stand()")
        page.wait_for_timeout(1600)
        pots2 = {p["key"]: p for p in page.evaluate("() => window.__w3d.queen.pots()")}
        expect("일어나면 뚜껑이 다시 닫힌다", pots2[near]["open"] < 0.05, pots2.get(near))
        expect("닫히면 국물·김이 사라진다",
               pots2[near]["soup"] is False and pots2[near]["steam"] is False, pots2.get(near))

        print("== 5) 더마 아키텍트존 — 의자 + 화장대 + 거울 ==")
        d = [s for s in page.evaluate("() => window.__w3d.seat.list()")
             if s["zone"] == "더마 아키텍트" and s["timer"] == "derma"]
        print("    더마 자리:", d)
        expect("더마 케어 타이머 자리 1개", len(d) == 1, d)
        page.evaluate("() => window.__w3d.players.tp(30.7, -13)")
        page.evaluate("(i) => window.__w3d.seat.sit(i)", d[0]["i"])
        page.wait_for_timeout(1500)
        m2 = page.evaluate("() => window.__w3d.players.mine()")
        expect("더마 의자에 앉았다", m2 and m2["sitting"] is True, m2)
        chip = page.evaluate("() => document.getElementById('timerChip').textContent")
        print("    타이머:", chip)
        expect("10분 더마 케어 타이머가 뜬다", "더마" in chip, chip)
        page.evaluate("() => { window.__w3d.players.focus();"
                      " window.__w3d.players.setCam(-1.05, .18, 4.2); }")
        page.wait_for_timeout(1400)
        canvas_shot(page, "e_derma_chair")
        page.screenshot(path=os.path.join(OUT, "e_derma_chair_screen.png"))
        page.evaluate("() => window.__w3d.players.setCam(-2.3, .22, 4.0);")
        page.wait_for_timeout(900)
        canvas_shot(page, "e_derma_mirror")
        page.evaluate("() => window.__w3d.seat.stand()")

        expect("마지막까지 콘솔 오류 0건", not errs, errs[:6])
        browser.close()

    print()
    if FAIL:
        print("실패 %d건:" % len(FAIL))
        for f in FAIL:
            print("  -", f)
        sys.exit(1)
    print("모든 점검 통과")


if __name__ == "__main__":
    main()
