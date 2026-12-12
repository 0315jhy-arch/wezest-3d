"""이번 수정 7가지 화면 점검 (헤드리스 크롬, 아이폰 크기).

  안내원 이름 · 하루 목표 · 하루 리셋 · 시상식 모달 · 가방 · 아이폰 하단

실행: sh bench/ui_fixes.sh
"""
import datetime
import json
import os
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5066"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)
STAMP = str(int(time.time()))[-5:]
NAME = "점검" + STAMP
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


IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 2,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}


def main():
    print("== 서버 API 점검 ==")
    shop = get("/api/shop?name=" + urllib.parse.quote(NAME))
    items = {i["id"]: i for i in shop["items"]}
    expect("가방 4종이 옷장 목록에 있다",
           all(k in items for k in ("bag_cross", "bag_backpack", "bag_tote", "bag_mini")),
           list(items)[:5])
    expect("가방은 남녀 공용", items["bag_cross"]["gender"] == "all", items["bag_cross"])
    expect("리본은 여자 전용", items["ribbon"]["gender"] == "f", items["ribbon"])
    board = get("/api/board")["board"]
    expect("전광판에 오늘 날짜(day)가 있다", bool(board.get("day")), board.get("day"))
    expect("전광판에 지난달 시상식 자리가 있다", "prev_awards" in board,
           list(board))

    # 남자 캐릭터는 리본을 살 수 없다
    post("/api/restore", {"name": NAME + "남", "coins": 3000, "gender": "m"})
    try:
        post("/api/shop/buy", {"name": NAME + "남", "item": "ribbon"})
        expect("남자 캐릭터는 리본 구매 불가", False)
    except Exception as exc:
        expect("남자 캐릭터는 리본 구매 불가", "다른 성별" in str(exc) or "403" in str(exc)
               or "400" in str(exc), exc)

    # 지난달 시상식 결과를 DB 에 미리 넣어 둔다(순위·단상 시트 확인용)
    db_path = os.environ.get("WEZEST3D_DB_PATH") or "/tmp/w3d_uifix.db"
    first = datetime.date.today().replace(day=1)
    prev = (first - datetime.timedelta(days=1)).strftime("%Y-%m")
    con = sqlite3.connect(db_path)
    for kind, name, score, detail in (
            ("core", "정하연", 210, "한 달 210개"),
            ("steady", "유경희", 28, "28일 참여"),
            ("audio", "김파트너", 22, "22일 완료")):
        con.execute("INSERT OR REPLACE INTO w3d_month_awards"
                    "(month, kind, name, score, detail, ts) VALUES(?,?,?,?,?,?)",
                    (prev, kind, name, score, detail, "2026-12-01T00:00:00"))
    con.commit()
    con.close()

    print("== 화면 점검 ==")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--no-sandbox"])
        ctx = browser.new_context(**IPHONE)
        ctx.add_init_script("""
          Object.defineProperty(document,'hidden',{get:()=>false});
          Object.defineProperty(document,'visibilityState',{get:()=>'visible'});
        """)
        page = ctx.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
        page.on("console", lambda m: errs.append("console:" + m.text)
                if m.type == "error" else None)
        page.goto(BASE + "/?manual=1", wait_until="load", timeout=120000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                              timeout=120000)
        page.fill("#nameInput", NAME)
        page.click("#enterBtn")
        page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
        page.wait_for_timeout(1500)
        expect("입장 후 콘솔 오류 0건", not errs, errs[:4])

        # 5) 안내원 이름
        npcs = page.evaluate("() => window.__w3d.check.npcNames()")
        expect("안내원 이름 5명", npcs == ["안내원1", "안내원2", "안내원3", "안내원4",
                                      "안내원5"], npcs)
        tags = page.evaluate("() => [window.__w3d.check.tagName('안내원3'),"
                             "window.__w3d.check.tagName('하연')]")
        expect("이름표: 안내원3 (님 없음) / 사람은 하연님", tags == ["안내원3", "하연님"], tags)

        # 6) 아이폰 하단
        vp = page.evaluate("() => window.__w3d.viewport()")
        print("   viewport:", vp)
        expect("캔버스가 화면 맨 위부터 시작", vp["canvas"]["top"] == 0, vp["canvas"])
        expect("캔버스가 화면 아래 끝까지 찼다(빈 띠 없음)",
               vp["canvas"]["bottom"] >= vp["inner"][1], vp)
        page.screenshot(path=os.path.join(OUT, "iphone_bottom.png"))

        # 2) 하루 목표
        idx1 = page.evaluate("() => window.__w3d.check.dailyGoalIndex('뉴핀달성하기')")
        page.evaluate("() => window.__w3d.zone.pv()")
        page.wait_for_timeout(400)
        text1 = page.inner_text("#pvGoalText")
        tips1 = page.inner_text("#pvGoalTips")
        page.wait_for_timeout(6000)
        text2 = page.inner_text("#pvGoalText")
        tips2 = page.inner_text("#pvGoalTips")
        expect("내 사업현황 목표가 6초 동안 바뀌지 않는다(하루 고정)", text1 == text2,
               (text1, text2))
        expect("꿀팁도 같이 고정", tips1 == tips2)
        expect("오늘 목표가 날짜 기준으로 정해진다(0~9)",
               isinstance(idx1, int) and 0 <= idx1 < 10, idx1)
        page.screenshot(path=os.path.join(OUT, "pv_goal.png"))
        page.evaluate("() => window.__w3d.zone.close()")

        # 3) 10코어 하루 리셋 — 자정을 넘기면 오늘 도장판을 새로 시작한다
        page.evaluate("""() => {
          const d=window.__w3d.check.kstDayKey();
          localStorage.removeItem('wezest3d.10core.'+d);
          window.__w3d.check.forceDay('2000-01-01');
          window.__w3d.check.syncCoreDay([]);
        }""")
        page.wait_for_timeout(400)
        after = page.evaluate("() => window.__w3d.check.look().checked")
        day = page.evaluate("() => window.__w3d.check.coreDay()")
        expect("날짜가 바뀌면 0/10 으로 새로 시작", after == 0, after)
        expect("오늘 날짜로 다시 맞춰진다", day == page.evaluate(
            "() => window.__w3d.check.kstDayKey()"), day)
        # 서버가 오늘 도장을 이미 갖고 있으면(다른 기기에서 찍음) 그 값을 따른다
        page.evaluate("""() => {
          window.__w3d.check.forceDay('2000-01-01');
          window.__w3d.check.syncCoreDay(['ride','book']);
        }""")
        page.wait_for_timeout(300)
        expect("서버가 오늘 도장을 알려 주면 그 값을 따른다",
               page.evaluate("() => window.__w3d.check.look().checked") == 2,
               page.evaluate("() => window.__w3d.check.look().checked"))
        # 도장판을 다시 초기화하고 도장 누르기 확인용으로
        page.evaluate("""() => {
          const d=window.__w3d.check.kstDayKey();
          localStorage.removeItem('wezest3d.10core.'+d);
          window.__w3d.check.forceDay('2000-01-01');
          window.__w3d.check.syncCoreDay([]);
        }""")
        page.wait_for_timeout(300)

        # 4) 시상식 모달
        pw = {"month": "2026-11", "label": "11월", "is_first_day": True,
              "items": [{"kind": "core", "title": "🏆 텐코어 우수자", "unit": "개",
                         "name": "정하연", "score": 210, "detail": "한 달 210개"},
                        {"kind": "steady", "title": "🔥 꾸준상", "unit": "일 참여",
                         "name": "유경희", "score": 28, "detail": "28일 참여"},
                        {"kind": "audio", "title": "🎧 음원듣기상", "unit": "일",
                         "name": "김파트너", "score": 22, "detail": "22일 완료"}]}
        page.evaluate("(pw) => window.__w3d.check.ceremony(pw,true)", pw)
        page.wait_for_timeout(700)
        visible = page.evaluate(
            "() => document.getElementById('ceremonyScrim').classList.contains('open')")
        body = page.inner_text("#ceremonyCard")
        expect("시상식 모달이 열린다", visible)
        expect("11월 시상식 제목", "11월 WEZEST 시상식" in body, body[:120])
        expect("세 부문 수상자가 모두 보인다",
               all(x in body for x in ("텐코어 우수자", "꾸준상", "음원듣기상",
                                        "정하연", "유경희", "김파트너")), body[:200])
        page.screenshot(path=os.path.join(OUT, "ceremony.png"))
        page.evaluate("() => document.getElementById('cwClose').click()")
        page.wait_for_timeout(300)
        expect("닫기가 된다", not page.evaluate(
            "() => document.getElementById('ceremonyScrim').classList.contains('open')"))
        seen = page.evaluate("() => localStorage.getItem('wezest3d.ceremony.2026-11.seen')")
        expect("본 날짜를 기억한다(하루 여러 번 안 뜸)", seen == "1", seen)

        # 4-2) 명예의 단상(이벤트존)·순위 시트에도 지난달 수상자가 보인다
        #      (시상식 표는 main() 처음에 미리 넣어 둔다 — 순위 캐시(12초)에 걸리지 않게)
        page.evaluate("() => window.__w3d.zone.rank()")
        page.wait_for_timeout(1200)
        rank_text = page.inner_text("#sheetBody")
        expect("순위 시트에 지난달 시상식이 보인다",
               all(x in rank_text for x in ("정하연", "유경희", "김파트너")), rank_text[:200])
        page.screenshot(path=os.path.join(OUT, "rank_ceremony.png"))
        page.evaluate("() => window.__w3d.zone.close()")
        page.evaluate("() => window.__w3d.zone.open('event')")
        page.wait_for_timeout(1200)
        ev_text = page.inner_text("#sheetBody")
        expect("명예의 단상(이벤트존)에도 지난달 수상자가 보인다",
               all(x in ev_text for x in ("정하연", "유경희", "김파트너")), ev_text[:200])
        page.screenshot(path=os.path.join(OUT, "event_ceremony.png"))
        page.evaluate("() => window.__w3d.zone.close()")
        page.wait_for_timeout(300)

        # 7) 가방
        post("/api/restore", {"name": NAME, "coins": 3000})
        post("/api/shop/buy", {"name": NAME, "item": "bag_cross"})
        page.evaluate("() => window.__w3d.check.equip('bag_cross')")
        page.wait_for_timeout(600)
        look = page.evaluate("() => window.__w3d.check.look()")
        expect("가방을 착용하면 내 캐릭터에 남는다", look["bag"] == "bag_cross", look)
        page.evaluate("() => window.__w3d.zone.shop('bag')")
        page.wait_for_selector('[data-preview="bag_cross"]', timeout=15000)
        page.wait_for_timeout(300)
        shop_text = page.inner_text("#sheetBody")
        expect("옷장에 가방 탭과 4종이 보인다",
               all(x in shop_text for x in ("크로스백", "백팩", "에코백", "미니 숄더백")),
               shop_text[:160])
        page.screenshot(path=os.path.join(OUT, "shop_bag.png"))
        page.evaluate("() => window.__w3d.zone.close()")
        page.wait_for_timeout(400)
        page.screenshot(path=os.path.join(OUT, "with_bag.png"))

        # 다시 들어와도 유지 (주소에서 manual 을 빼고 자동 로그인으로)
        page.goto(BASE + "/", wait_until="load", timeout=120000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                              timeout=120000)
        page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
        page.wait_for_timeout(1200)
        look2 = page.evaluate("() => window.__w3d.check.look()")
        expect("새로고침해도 가방이 유지된다", look2["bag"] == "bag_cross", look2)

        expect("마지막까지 콘솔 오류 0건", not errs, errs[:5])
        browser.close()

    print()
    if FAIL:
        print("실패 %d건: %s" % (len(FAIL), FAIL))
        sys.exit(1)
    print("모두 통과")


if __name__ == "__main__":
    main()
