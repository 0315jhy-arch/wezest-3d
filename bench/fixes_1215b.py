"""2026-12-15 두 번째 6건 점검 (헤드리스 크롬 · 아이폰 크기).

  1. 퀸쿡 — 오른손이 국자 손잡이를 잡고 국자 머리가 냄비 국물 안에서 원을 그린다
  2. 더마존 — 화장대 앞 의자에 걷어가서도/눌러도 앉고 10분 타이머가 뜬다 + 화장대 위
     더마 아키텍트가 의자 쪽을 보고 있다(앞모습)
  3. 피드 — 글 지우기(두 번 확인) · 댓글 달기/지우기 (서버·화면 모두)
  4. 신뢰 쌓기존 — 두 의자가 테이블 가운데를 바라본다
  5. 사업 설명존 — 퀴즈 + "소비자에게는 이렇게 설명해보세요!" + 사업 설명 도장

실행: sh bench/fixes_1215b.sh
"""
import json
import math
import os
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5078"
DB_PATH = os.environ.get("WEZEST3D_DB_PATH", "/tmp/w3d_fixb.db")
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
    "viewport": {"width": 430, "height": 860},
    "device_scale_factor": 2,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}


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
    import base64
    path = os.path.join(OUT, name)
    open(path, "wb").write(base64.b64decode(url.split(",")[1]))
    return path


def find_post(posts, pid):
    for p in posts:
        if p["id"] == pid:
            return p
    return None


def page_shot(page, name):
    """전체 화면 캡처 — 가끔 "Unable to capture screenshot" 이 나면 한 번 더 시도한다."""
    path = os.path.join(OUT, name)
    for i in range(3):
        try:
            page.screenshot(path=path, timeout=20000)
            return path
        except Exception:
            page.wait_for_timeout(500)
    print("  ! 캡처를 못 했어요:", name)
    return None


def api_tests():
    print("== 피드 댓글·지우기 (서버) ==")
    r = post("/api/feed", {"name": NAME, "text": "점검 글 " + STAMP, "photo": "", "kind": "feed"})
    pid = r["post"]["id"]
    expect("피드 글을 올린다", pid > 0, r)
    post("/api/feed/like", {"name": NAME, "id": pid})
    c1 = post("/api/feed/comment", {"name": NAME, "id": pid, "text": "첫 댓글 " + STAMP})
    cid = c1["comment"]["id"]
    expect("댓글을 단다", cid > 0, c1)
    lst = get("/api/feed")["posts"]
    p = find_post(lst, pid)
    expect("GET /api/feed 에 comments 가 들어온다",
           p and len(p.get("comments") or []) == 1 and p.get("comment_count") == 1, p)
    expect("댓글 내용·이름이 맞다",
           p and p["comments"][0]["text"] == "첫 댓글 " + STAMP
           and p["comments"][0]["name"] == NAME, p and p.get("comments"))

    # 200자 제한
    long_text = "가" * 260
    c2 = post("/api/feed/comment", {"name": NAME, "id": pid, "text": long_text})
    expect("댓글은 200자까지만 저장된다", len(c2["comment"]["text"]) == 200,
           len(c2["comment"]["text"]))
    post("/api/feed/comment/delete", {"name": NAME, "id": c2["comment"]["id"]})

    # 남의 글에 달린 남의 댓글은 못 지운다
    other = NAME + "B"
    r2 = post("/api/feed", {"name": other, "text": "남의 글 " + STAMP, "photo": "", "kind": "feed"})
    pid2 = r2["post"]["id"]
    c3 = post("/api/feed/comment", {"name": other, "id": pid2, "text": "남의 글 댓글"})
    try:
        post("/api/feed/comment/delete", {"name": NAME, "id": c3["comment"]["id"]})
        bad = False
    except urllib.error.HTTPError:
        bad = True
    expect("내가 쓰지 않은 남의 글·남의 댓글은 못 지운다", bad)
    post("/api/feed/delete", {"name": other, "id": pid2})

    # 댓글 지우기
    post("/api/feed/comment/delete", {"name": NAME, "id": cid})
    p = find_post(get("/api/feed")["posts"], pid)
    expect("댓글을 지우면 목록에서 빠진다",
           p and cid not in [c["id"] for c in (p.get("comments") or [])], p)

    # 글 지우기 → 좋아요·댓글도 같이
    c4 = post("/api/feed/comment", {"name": NAME, "id": pid, "text": "지우기 직전 댓글"})
    with sqlite3.connect(DB_PATH) as db:
        before_likes = db.execute("SELECT COUNT(*) FROM w3d_feed_likes WHERE post_id=?",
                                  (pid,)).fetchone()[0]
        before_comments = db.execute(
            "SELECT COUNT(*) FROM w3d_feed_comments WHERE post_id=?", (pid,)).fetchone()[0]
    expect("지우기 전에 좋아요·댓글이 달려 있다", before_likes >= 1 and before_comments >= 1,
           (before_likes, before_comments))
    post("/api/feed/delete", {"name": NAME, "id": pid})
    expect("글을 지우면 피드에서 빠진다", find_post(get("/api/feed")["posts"], pid) is None)
    with sqlite3.connect(DB_PATH) as db:
        left_likes = db.execute("SELECT COUNT(*) FROM w3d_feed_likes WHERE post_id=?",
                                (pid,)).fetchone()[0]
        left_comments = db.execute(
            "SELECT COUNT(*) FROM w3d_feed_comments WHERE post_id=?", (pid,)).fetchone()[0]
    expect("글을 지우면 좋아요·댓글도 같이 지워진다", left_likes == 0 and left_comments == 0,
           (left_likes, left_comments))


def main():
    api_tests()

    # 화면 점검용 글 두 개
    pids = []
    for i in range(2):
        r = post("/api/feed", {"name": NAME, "text": "화면 점검 글 %d %s" % (i + 1, STAMP),
                               "photo": "", "kind": "feed"})
        pids.append(r["post"]["id"])
    post("/api/feed/comment", {"name": NAME, "id": pids[1], "text": "먼저 달린 댓글"})

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--no-sandbox"])
        ctx = b.new_context(**IPHONE)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: (errors.append(str(e)), print("PAGEERROR", e)))
        page.goto(BASE + "/?manual=1", wait_until="load", timeout=120000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                               timeout=120000)
        page.fill("#nameInput", NAME)
        page.click("#enterBtn")
        page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
        page.wait_for_timeout(2200)
        expect("화면에 스크립트 오류가 없다", not errors, errors[:2])

        def dismiss_push():
            """아이폰 안내(홈 화면 추가) 시트가 화면을 덮으면 터치가 먹지 않는다."""
            page.evaluate("() => {const n=document.getElementById('pushSheet');if(n)n.remove();}")

        dismiss_push()

        # ------------------------------------------------ 1) 퀸쿡존 국자
        print("== 1) 퀸쿡존 국자 ==")
        seats = page.evaluate("() => window.__w3d.seat.list()")
        q = [s for s in seats if s["zone"] == "퀸쿡존"]
        # 앞쪽(ry=0)과 뒤쪽(ry=π) 스툴 모두 확인한다
        for pick in (q[0], [s for s in q if abs(s["ry"] - 3.1416) < .01][0]):
            page.evaluate("(i) => window.__w3d.seat.sit(i)", pick["i"])
            page.wait_for_timeout(2200)
            info = page.evaluate("() => window.__w3d.cook.info()")
            tag = "앞쪽" if abs(pick["ry"]) < .01 else "뒤쪽"
            expect("%s 스툴: 앉으면 요리(국자) 상태가 된다" % tag, info and info["cook"], info)
            expect("%s 스툴: 오른손이 국자 손잡이 끝을 잡는다 (손–손잡이 거리 < 0.03)" % tag,
                   info and info["gripGap"] < 0.03, info and info["gripGap"])
            expect("%s 스툴: 국자 머리가 냄비 가운데 반경 0.14 안에 있다" % tag,
                   info and info["bowlRad"] <= 0.14, info and info.get("bowlRad"))
            expect("%s 스툴: 국자 머리가 냄비 안(높이·반경)에 잠겨 있다" % tag,
                   info and info["bowlInPot"] and info["bowlLocal"][1] < .47,
                   info and info.get("bowlLocal"))
            page.evaluate("() => window.__w3d.seat.stand()")
            page.wait_for_timeout(500)
        page.evaluate("(i) => window.__w3d.seat.sit(i)", q[0]["i"])
        page.wait_for_timeout(2200)
        # 휘젓는 동안 계속 냄비 안인지 1.6초 동안 여러 번 본다
        worst = 0.0
        out_count = 0
        for _ in range(8):
            page.wait_for_timeout(200)
            i2 = page.evaluate("() => window.__w3d.cook.info()")
            worst = max(worst, i2["bowlRad"])
            if not i2["bowlInPot"]:
                out_count += 1
        expect("휘저어도 국자 머지가 냄비 밖으로 나가지 않는다 (최대 반경 %.3f)" % worst,
               worst <= 0.14 and out_count == 0, (worst, out_count))
        key = page.evaluate("() => window.__w3d.queen.nearest()")
        pot = page.evaluate("(k) => window.__w3d.queen.pos(k)", key)
        px, py, pz = pot["x"], pot["y"], pot["z"]
        canvas_shot(page, "fix6_1_queen_ladle.jpg",
                    [px - 2.6, py + 2.6, pz + 2.2], [px, py + 0.6, pz])
        canvas_shot(page, "fix6_1c_queen_pose.jpg",
                    [px + 2.4, py + 3.3, pz + 3.0], [px, py + 0.55, pz])
        page.evaluate("() => window.__w3d.players.setCam(2.995,.52,9.5)")
        page.evaluate("() => window.__w3d.players.focus()")
        page.wait_for_timeout(700)
        dismiss_push()
        page_shot(page, "fix6_1b_queen_screen.png")
        page.evaluate("() => window.__w3d.seat.stand()")
        page.wait_for_timeout(600)

        # ------------------------------------------------ 2) 더마존 의자 + 앞모습
        print("== 2) 더마존 의자·화장대 ==")
        seats = page.evaluate("() => window.__w3d.seat.list()")
        d = [s for s in seats if s["zone"] == "더마 아키텍트" and s["timer"] == "derma"][0]
        expect("더마 의자에 뒤쪽으로 걸어갈 자리(approach)가 있다",
               d["approach"] == [-1.35, 0], d["approach"])

        # (a) 실제 손가락 터치로 의자를 눌러 앉기
        sx, sz = d["x"], d["z"]
        page.evaluate("([x,z]) => window.__w3d.players.tp(x,z)", [sx - 1.7, sz])
        page.evaluate("() => window.__w3d.players.setCam(-Math.PI/2,.55,7.0)")
        page.evaluate("() => window.__w3d.players.focus()")
        page.wait_for_timeout(900)
        scr = page.evaluate("(i) => window.__w3d.seat.screen(i)", d["i"])
        expect("의자가 화면 안에 보인다", scr and scr["onScreen"], scr)
        if scr and scr["onScreen"]:
            page.mouse.click(scr["x"], scr["y"])
            page.wait_for_timeout(900)
        cur = page.evaluate("() => window.__w3d.seat.current()")
        expect("화장대 앞 의자를 누르면 그 자리에 앉는다",
               cur and cur["zone"] == "더마 아키텍트", cur)
        timer_ok = True
        try:
            page.wait_for_function(
                """() => {const w=document.getElementById('timerWrap');
                     const c=document.getElementById('timerChip');
                     return getComputedStyle(w).display!=='none' && c.textContent.indexOf('더마')>=0;}""",
                timeout=8000)
        except Exception:
            timer_ok = False
        timer = page.evaluate("() => {const w=document.getElementById('timerWrap');"
                              "const c=document.getElementById('timerChip');"
                              "const s=window.__w3d.seat.current();"
                              "return {show:getComputedStyle(w).display!=='none',txt:c.textContent,seat:s};}")
        expect("앉으면 더마 10분 타이머가 뜨고 '더마 케어'라고 나온다", timer_ok, timer)

        page.evaluate("() => window.__w3d.players.setCam(2.995,.52,9.5)")
        page.evaluate("() => window.__w3d.players.focus()")
        page.wait_for_timeout(700)
        dismiss_push()
        page_shot(page, "fix6_2a_derma_sit.png")
        canvas_shot(page, "fix6_2b_derma_chair.jpg",
                    [sx - 3.4, 2.6, sz - 3.2], [sx + 1.3, 1.75, sz + 0.1])
        # 화장대 위 더마 아키텍트 앞모습 (SKIN FITNESS 빨간 화면이 의자 쪽을 봄)
        page.evaluate("() => window.__w3d.seat.stand()")
        page.evaluate("() => window.__w3d.players.hideMe(true)")
        page.wait_for_timeout(300)
        wx, wz = sx + 1.26 * 1.3, sz + 0.66 * 1.3     # 화장대 위 스틱의 월드 위치
        canvas_shot(page, "fix6_2c_derma_front.jpg",
                    [wx - 2.3, 2.3, wz - 0.2], [wx, 1.55, wz])
        page.evaluate("() => window.__w3d.players.hideMe(false)")
        page.wait_for_timeout(300)

        # (b) 걸어가서 앉기 — 앉기 버튼
        page.evaluate("() => window.__w3d.seat.stand()")
        page.evaluate("([x,z]) => window.__w3d.players.tp(x,z)", [d["x"] - 1.6, d["z"]])
        page.wait_for_timeout(700)
        dismiss_push()
        page.click("#seatBtn")
        ok = True
        try:
            page.wait_for_function(
                "() => {const c=window.__w3d.seat.current();return !!c&&c.zone==='더마 아키텍트';}",
                timeout=9000)
        except Exception:
            ok = False
        expect("걸어가서 앉기(앉기 버튼)로도 의자에 앉는다", ok)
        page.evaluate("() => window.__w3d.seat.stand()")
        page.wait_for_timeout(400)

        # ------------------------------------------------ 4) 신뢰 쌓기존 의자 방향
        print("== 4) 신뢰 쌓기존 의자 ==")
        seats = page.evaluate("() => window.__w3d.seat.list()")
        tr = [s for s in seats if s["zone"] == "신뢰 쌓기존" and not s["bike"]]
        # 소파(ry=0)를 빼고, 테이블을 보도록 돌린 의자 두 개
        chairs = [s for s in tr if abs(s["ry"]) > 1e-6]
        SPREAD = 98.0 / 66.0
        table = (11.0 * SPREAD, -17.9 * SPREAD)
        expect("신뢰 쌓기존 의자 두 개를 찾았다", len(chairs) == 2, tr)
        for c in chairs:
            want = math.atan2(table[0] - c["x"], table[1] - c["z"])
            diff = abs(math.atan2(math.sin(c["ry"] - want), math.cos(c["ry"] - want)))
            fx, fz = math.sin(c["ry"]), math.cos(c["ry"])
            dx, dz = table[0] - c["x"], table[1] - c["z"]
            n = math.hypot(dx, dz)
            dot = (fx * dx + fz * dz) / n
            expect("의자 x=%.1f 가 테이블 가운데를 본다 (각도차 %.3f rad)" % (c["x"], diff),
                   diff < 0.02 and dot > 0.999, (c["ry"], want, dot))
        canvas_shot(page, "fix6_4_trust_chairs.jpg",
                    [table[0] - 7.6, 4.4, table[1] + 4.6], [table[0] + 0.4, 0.9, table[1] - 0.4])

        # ------------------------------------------------ 3) 피드 화면 (지우기·댓글)
        print("== 3) 피드 댓글·지우기 화면 ==")
        page.evaluate("() => window.__w3d.zone.feed()")
        page.wait_for_timeout(1400)
        cards = page.evaluate("() => document.querySelectorAll('#sheetBody .feed-card').length")
        expect("피드 카드가 그려진다", cards >= 2, cards)
        expect("카드마다 🗑 지우기 버튼이 있다",
               page.evaluate("""() => {const b=document.querySelector('[data-feed-del]');
                    return !!b && b.textContent.indexOf('지우기')>=0;}"""))
        expect("💬 댓글 N 이 보인다", page.evaluate(
            """() => {const b=document.querySelector('[data-cm-count]');return b?b.textContent:null;}""") is not None)

        # 댓글 달기 (입력 후 Enter)
        target = page.evaluate("""() => {const p=document.querySelectorAll('#sheetBody .feed-card');
             const p0=p[p.length-1]; return p0?+p0.dataset.post:0;}""")
        before = int(page.evaluate(
            "(id) => document.querySelector('[data-cm-count=\"'+id+'\"]').textContent", target))
        page.fill('[data-cm-input="%d"]' % target, "화면에서 단 댓글 " + STAMP)
        page.press('[data-cm-input="%d"]' % target, "Enter")
        page.wait_for_timeout(1200)
        after = int(page.evaluate(
            "(id) => document.querySelector('[data-cm-count=\"'+id+'\"]').textContent", target))
        expect("댓글을 달면 개수가 바로 늘어난다", after == before + 1, (before, after))
        said_ok = page.evaluate(
            "([id,t]) => {const c=document.querySelector('[data-post=\"'+id+'\"]');"
            "return !!c && c.querySelector('.fc-cm-list').textContent.indexOf(t)>=0;}",
            [target, "화면에서 단 댓글 " + STAMP])
        expect("댓글 목록에 방금 쓴 댓글이 보인다", said_ok)
        page_shot(page, "fix6_3a_feed_comment.png")

        # 서버에도 남았는지
        p = find_post(get("/api/feed")["posts"], target)
        expect("댓글이 서버에도 저장됐다",
               p and any(c["text"] == "화면에서 단 댓글 " + STAMP for c in p["comments"]), p)

        # 내가 쓴 댓글 지우기 (화면에서 두 번 — ✕ → 지울까요?)
        cnt_before = int(page.evaluate(
            "(id) => document.querySelector('[data-cm-count=\"'+id+'\"]').textContent", target))
        page.evaluate("""(id) => {const c=document.querySelector('[data-post="'+id+'"]');
             const d=c&&c.querySelector('.fc-cm-del'); if(d) d.click();}""", target)
        page.wait_for_timeout(300)
        armed_txt = page.evaluate(
            """(id) => {const c=document.querySelector('[data-post="'+id+'"]');
                 const d=c&&c.querySelector('.fc-cm-del'); return d?d.textContent:'none';}""", target)
        expect("댓글 ✕ 를 한 번 누르면 '지울까요?'로 바뀐다", "지울까요" in (armed_txt or ""), armed_txt)
        page.evaluate("""(id) => {const c=document.querySelector('[data-post="'+id+'"]');
             const d=c&&c.querySelector('.fc-cm-del'); if(d) d.click();}""", target)
        page.wait_for_timeout(900)
        cnt_after = int(page.evaluate(
            "(id) => document.querySelector('[data-cm-count=\"'+id+'\"]').textContent", target))
        expect("두 번째로 누르면 댓글이 지워지고 개수가 준다",
               cnt_after == cnt_before - 1, (cnt_before, cnt_after))
        page_shot(page, "fix6_3a2_feed_cm_del.png")

        # 글 지우기 — 두 번 눌러야 지워진다
        page.evaluate("""(id) => document.querySelector('[data-feed-del="'+id+'"]').click()""", target)
        page.wait_for_timeout(250)
        armed = page.evaluate(
            "(id) => document.querySelector('[data-feed-del=\"'+id+'\"]').textContent", target)
        still = page.evaluate("(id) => !!document.querySelector('[data-post=\"'+id+'\"]')", target)
        expect("🗑 를 한 번 누르면 '정말 지울까요?'로 바뀌고 아직 안 지워진다",
               "지울까요" in armed and still, armed)
        page.evaluate("""(id) => document.querySelector('[data-feed-del="'+id+'"]').click()""", target)
        page.wait_for_timeout(1200)
        gone = page.evaluate("(id) => !!document.querySelector('[data-post=\"'+id+'\"]')", target)
        expect("두 번째로 누르면 카드가 사라진다", not gone)
        expect("서버에서도 지워졌다", find_post(get("/api/feed")["posts"], target) is None)
        page_shot(page, "fix6_3b_feed_deleted.png")
        page.evaluate("() => window.__w3d.zone.close()")
        page.wait_for_timeout(400)

        # ------------------------------------------------ 5) 사업 설명 퀴즈
        print("== 5) 사업 설명존 퀴즈 ==")
        page.evaluate("() => window.__w3d.zone.open('explain')")
        page.wait_for_timeout(900)
        nq = page.evaluate("() => document.querySelectorAll('#eqBox [data-eq-opt]').length")
        prog = page.evaluate("() => (document.getElementById('eqProg')||{}).textContent")
        expect("퀴즈가 보기와 함께 뜬다", nq >= 3, nq)
        expect("문제 번호/전체 개수가 보인다", prog and "/" in prog, prog)
        page_shot(page, "fix6_5a_quiz.png")

        # 첫 문제의 정답을 골라 본다
        page.evaluate("() => window.__w3d.explain.quiz()")
        ans = page.evaluate("() => window.__w3d.explain.answer()")
        page.evaluate("(i) => document.querySelector('[data-eq-opt=\"'+i+'\"]').click()", ans["ok"])
        page.wait_for_timeout(500)
        said = page.evaluate("() => {const e=document.getElementById('eqSay');return e?e.textContent:'';}")
        head = page.evaluate(
            "() => {const e=document.querySelector('.eq-say-head');return e?e.textContent:'';}")
        why = page.evaluate("() => {const e=document.querySelector('.eq-why');return e?e.textContent:'';}")
        expect("정답을 고르면 해설이 바로 나온다", "정답" in why, why[:60])
        expect("💬 소비자에게는 이렇게 설명해보세요! 가 함께 뜬다",
               "소비자에게는 이렇게 설명해보세요" in head, head)
        expect("소비자에게 건넬 말이 채워진다", len(said) > 25, said[:60])
        expect("복사 버튼이 있다", page.evaluate("() => !!document.getElementById('eqCopy')"))
        expect("사업 설명 완료 체크 버튼이 함께 뜬다",
               page.evaluate("() => !!document.getElementById('eqStamp')"))
        page_shot(page, "fix6_5b_quiz_answer.png")

        # 다음 문제
        page.evaluate("() => document.getElementById('eqNext').click()")
        page.wait_for_timeout(400)
        prog2 = page.evaluate("() => (document.getElementById('eqProg')||{}).textContent")
        expect("다음 문제로 넘어간다", prog2 and prog2.startswith("2"), prog2)
        page.evaluate("() => window.__w3d.zone.close()")
        page.wait_for_timeout(300)

        # 도장 체크
        page.evaluate("() => window.__w3d.zone.open('explain')")
        page.wait_for_timeout(700)
        page.evaluate("(i) => document.querySelector('[data-eq-opt=\"'+i+'\"]').click()",
                      page.evaluate("() => window.__w3d.explain.answer()")["ok"])
        page.wait_for_timeout(300)
        page.evaluate("() => document.getElementById('eqStamp').click()")
        page.wait_for_timeout(700)
        done = page.evaluate("() => window.__w3d.explain.stamp()")
        expect("퀴즈를 풀고 사업 설명 도장을 찍는다", done, done)
        page_shot(page, "fix6_5c_stamp.png")

        b.close()

    print()
    if FAIL:
        print("✗ 실패 %d건: %s" % (len(FAIL), " / ".join(FAIL)))
        sys.exit(1)
    print("✓ 6건 점검 모두 통과")


if __name__ == "__main__":
    main()
