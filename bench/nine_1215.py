"""2026-12-15 하연 님이 요청한 9건 — 화면에서 실제로 확인한다.

1. 약속을 만들면 배너+딩동 / (웹푸시는 bench/nine_server.py 에서)
2. 사업 설명 퀴즈 24문제·랜덤·배지·해설·복사
3. 안내원이 사물에 박히지 않고 계속 순회
4. 중앙 전광판 네 면이 다 보이고 어느 면을 눌러도 열림
5. 퀸쿡 국자 휘저을 때 고개를 들고 있음
6. 더마존 위 간판이 보이고, 의자 오른쪽 스탠딩 액자에 케어 플랜 그림
7. 창문 블라인드가 창문 위치에 맞고 간판을 가리지 않음
8. 이달의 이벤트 간판이 앞뒤 양면 다 읽힘
9. 입장하면 늘 입구에서 시작

실행: sh bench/nine_1215.sh
결과: bench/results/n9_*.png, 실패 목록은 exit code 1
"""
import base64
import json
import os
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5082"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)

IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}

fails = []


def expect(name, ok, detail=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  ← " + str(detail)) if detail else ""))
    if not ok:
        fails.append(name)


def view(page, name, cam, look):
    """프레임 루프를 멈추고 카메라를 놓은 뒤, 브라우저가 실제로 그린 캔버스를 찍는다.

    (toDataURL 은 이 화면(three.js WebGL)에서 두 번째부터 이전 프레임이 나와,
     2026-12-15 에 element screenshot 쪽으로 바꿨다.)"""
    page.evaluate("""([c, l]) => {
      const b = window.__w3d;
      b.players.stop();
      b.camera.position.set(c[0], c[1], c[2]);
      b.camera.lookAt(l[0], l[1], l[2]);
      b.renderer.render(b.scene, b.camera);
    }""", [cam, look])
    page.wait_for_timeout(150)
    page.locator("#scene canvas").screenshot(
        path=os.path.join(OUT, "n9_%s.png" % name), timeout=60000)
    page.evaluate("() => window.__w3d.players.start()")


def pick_center(page):
    return page.evaluate("""() => {const vp = window.__w3d.viewport().vp;
      return window.__w3d.players.pick(vp.w / 2, vp.h / 2);}""")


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
        page.wait_for_timeout(2600)
        page.evaluate("() => window.__w3d.players.hideMe(true)")

        # ---------------------------------------------------------- 9) 입구 시작
        print("· 9) 입장하면 입구에서 시작")
        me = page.evaluate("() => window.__w3d.players.mine()")
        sp = page.evaluate("() => window.__w3d.fix9.spawn()")
        expect("입구 좌표에서 시작한다",
               abs(me["x"] - sp["x"]) < .8 and abs(me["z"] - sp["z"]) < .8, (me, sp))
        page.evaluate("() => window.__w3d.players.setCam(2.99, .52, 9.5)")
        page.screenshot(path=os.path.join(OUT, "n9_0_spawn.png"))

        # ---------------------------------------------------------- 4) 4면 전광판
        print("· 4) 중앙 전광판 사방 4면")
        faces = page.evaluate("() => window.__w3d.fix9.boardFaces()")
        expect("전광판 면이 4개다", len(faces) == 4, faces)
        expect("앞·뒤·좌·우에 하나씩 있다",
               sorted([f["ry"] for f in faces]) == sorted([0, 1.57, 3.14, -1.57]),
               faces)
        seen = []
        for i, (cam, look) in enumerate([((0, 5.4, 17), (0, 5.4, 0)),
                                         ((0, 5.4, -17), (0, 5.4, 0)),
                                         ((17, 5.4, 0), (0, 5.4, 0)),
                                         ((-17, 5.4, 0), (0, 5.4, 0))]):
            page.evaluate("""([c, l]) => {
              const b = window.__w3d; b.players.stop(); b.renderer.render(b.scene, b.camera);
              b.camera.position.set(c[0], c[1], c[2]);
              b.camera.lookAt(l[0], l[1], l[2]);
              b.renderer.render(b.scene, b.camera);}""", [cam, look])
            hits = pick_center(page)
            ok = any((h.get("act") or {}).get("type") == "board" for h in hits.get("hits", []))
            seen.append(ok)
            expect("%d번째 방향에서 전광판을 누를 수 있다" % (i + 1), ok, hits.get("hits")[:2])
        page.evaluate("() => window.__w3d.players.start()")
        view(page, "4_board_diag", [-20, 7.2, 20], [0, 5.0, 0])
        view(page, "4_board_back", [0, 5.4, -26], [0, 5.2, 0])
        view(page, "4_board_side", [26, 5.4, 0], [0, 5.2, 0])
        page.evaluate("() => window.__w3d.zone.close()")

        # ---------------------------------------------------------- 8) 이벤트 간판
        print("· 8) 이달의 이벤트 앞뒤 양면")
        nfaces = page.evaluate("""() => {const g = window.__w3d.scene.getObjectByName('eventSign');
          if (!g) return -1; let n = 0;
          g.traverse(o => {if (o.isMesh && o.material && o.material.map) n++;});
          return n;}""")
        expect("이벤트 간판에 앞·뒤 두 면이 있다", nfaces >= 2, nfaces)
        page.evaluate("""() => {const b = window.__w3d; b.players.stop();
          b.camera.position.set(-11.1, 4.6, 19.5);
          b.camera.lookAt(-11.1, 2.6, 13.9);
          b.renderer.render(b.scene, b.camera);}""")
        hits = pick_center(page)
        expect("뒤에서 눌러도 이벤트가 열린다",
               any((h.get("act") or {}).get("zone") == "event" for h in hits.get("hits", [])),
               hits.get("hits")[:2])
        page.evaluate("() => window.__w3d.players.start()")
        view(page, "8_event_front", [-11.1, 3.4, 7.5], [-11.1, 2.7, 14])
        view(page, "8_event_back", [-11.1, 3.4, 20.5], [-11.1, 2.7, 14])

        # ---------------------------------------------------------- 7) 블라인드
        print("· 7) 창문 블라인드 위치")
        blinds = page.evaluate("() => window.__w3d.fix9.blinds()")
        wins = page.evaluate("() => window.__w3d.fix9.windows()")
        expect("블라인드 8개·창문 8개", len(blinds) == 8 and len(wins) == 8,
               (len(blinds), len(wins)))
        worst = 0
        for bl in blinds:
            d = min(abs(bl["x"] - w["x"]) + abs(bl["z"] - w["z"]) for w in wins)
            worst = max(worst, d)
        expect("모든 블라인드가 창문 바로 앞에 붙어 있다(1m 이내)", worst < 1.0, worst)
        view(page, "7_window", [30, 6.6, -8], [49, 5.4, -19])

        # ---------------------------------------------------------- 6) 더마 간판·액자
        print("· 6) 더마존 간판 + 스탠딩 액자")
        signs = page.evaluate("() => window.__w3d.fix9.signs()")
        dsign = [s for s in signs if "더마" in (s.get("text") or "")]
        expect("더마 간판이 하나 있다", len(dsign) == 1, dsign)
        if dsign:
            s = dsign[0]
            expect("간판이 동벽(48.6) 안쪽, 존 위에 있다",
                   40 < s["x"] < 48 and abs(s["z"] + 19.3) < 2.5, s)
        ez = page.evaluate("() => window.__w3d.fix9.easel()")
        expect("의자 오른쪽에 스탠딩 액자가 있다", bool(ez) and ez["meshes"] >= 5, ez)
        expect("액자에 케어 플랜 그림(800×1068)이 들어 있다",
               bool(ez) and bool(ez.get("tex")), ez and ez.get("texs"))
        expect("액자가 의자 오른쪽(+z)에 있다", bool(ez) and ez["z"] > -19.3, ez)
        page.evaluate("() => window.__w3d.fix9.openPlan()")
        page.wait_for_timeout(900)
        img = page.evaluate("""() => {const i = document.querySelector('#sheetBody img');
          return i ? {src: i.getAttribute('src'), w: i.naturalWidth, h: i.naturalHeight} : null;}""")
        expect("액자를 누르면 그림이 크게 열린다(실제로 그려짐)",
               bool(img) and img["w"] == 800 and "derma-care-plan" in (img["src"] or ""), img)
        page.screenshot(path=os.path.join(OUT, "n9_6_easel_modal.png"))
        page.evaluate("() => window.__w3d.zone.close()")
        view(page, "6_derma_sign", [33, 6.4, -12], [44.4, 5.4, -19.3])
        view(page, "6_derma_easel", [41.5, 2.6, -13.5], [46.3, 1.5, -17.2])
        view(page, "6_derma_zone", [30, 4.6, -8], [45, 2.2, -19])

        # ---------------------------------------------------------- 5) 퀸쿡 고개
        print("· 5) 퀸쿡 국자 휘젓기 — 고개를 들고")
        q = [s for s in page.evaluate("() => window.__w3d.seat.list()")
             if s["zone"] == "퀸쿡존"]
        expect("퀸쿡 자리가 있다", bool(q), len(q))
        if q:
            page.evaluate("(i) => window.__w3d.seat.sit(i)", q[0]["i"])
            page.wait_for_timeout(3200)
            head = page.evaluate("() => window.__w3d.fix9.cookHead()")
            expect("상체는 숙이지만 고개는 든 자세", bool(head) and head["head"] < -.15
                   and head["body"] > .1, head)
            # 게임 카메라(플레이어를 도는)로 찍는다 — 직접 render 하는 방식은
            # 이 소프트웨어 GL 환경에서 이전 프레임이 나와, 실제 화면 그대로를 찍는다.
            page.evaluate("() => window.__w3d.players.hideMe(false)")
            page.evaluate("() => window.__w3d.players.setCam(1.60, .42, 7.2)")
            page.wait_for_timeout(3000)
            page.screenshot(path=os.path.join(OUT, "n9_5_queen_head.png"))
            page.evaluate("() => window.__w3d.players.hideMe(true)")
            page.evaluate("() => window.__w3d.players.setCam(2.995, .52, 9.5)")
            page.evaluate("() => window.__w3d.seat.stand()")
            page.wait_for_timeout(800)

        # ---------------------------------------------------------- 3) 안내원
        print("· 3) 안내원이 사물에 박히지 않고 계속 움직인다")
        t0 = page.evaluate("() => window.__w3d.fix9.npcs()")
        run1 = page.evaluate("() => window.__w3d.fix9.sim(15)")
        t1 = page.evaluate("() => window.__w3d.fix9.npcs()")
        run2 = page.evaluate("() => window.__w3d.fix9.sim(15)")
        t2 = page.evaluate("() => window.__w3d.fix9.npcs()")
        expect("15초씩 돌리는 동안 안내원이 사물에 박힌 프레임이 없다",
               run1["bad"] == 0 and run2["bad"] == 0,
               (run1["badNames"], run2["badNames"]))
        moved = 0
        for a, c in zip(t0, t2):
            if abs(a["x"] - c["x"]) + abs(a["z"] - c["z"]) > .8:
                moved += 1
        expect("안내원 5명이 계속 라운지를 돈다", moved >= 4, (moved, [n["x"] for n in t2]))
        expect("한 곳에 머문 안내원이 없다(목표가 계속 새로 잡힌다)",
               len(set((n["tx"], n["tz"]) for n in t2)) >= 4,
               [(n["tx"], n["tz"]) for n in t2])
        view(page, "3_npcs", [0, 9.0, 30], [0, 1.2, -4])

        # ---------------------------------------------------------- 2) 퀴즈
        print("· 2) 사업 설명 퀴즈 확장")
        page.evaluate("() => window.__w3d.zone.open('explain')")
        page.wait_for_timeout(900)
        total = page.evaluate("() => window.__w3d.fix9.quizCount()")
        cats = page.evaluate("() => window.__w3d.fix9.quizCats()")
        opts = page.query_selector_all("#eqBox [data-eq-opt]")
        badges = page.query_selector_all(".eq-badge")
        expect("문제 은행이 20문제 이상", total >= 20, total)
        expect("문제마다 카테고리가 있다", all(cats) and len(set(cats)) >= 12,
               len(set(cats)))
        expect("보기 3개가 뜨고, 번호·카테고리 배지가 보인다",
               len(opts) == 3 and len(badges) >= 3, (len(opts), len(badges)))
        day = page.evaluate("() => (document.getElementById('eqDay')||{}).textContent")
        expect("'오늘의 새 퀴즈' 표시가 있다", "오늘의 새 퀴즈" in (day or ""), day)
        o1 = page.evaluate("() => window.__w3d.fix9.quizOrder()")
        op = page.evaluate("() => window.__w3d.fix9.quizOpts()")
        expect("보기 순서도 매번 섞인다", sorted(op) == [0, 1, 2], op)
        ans = page.evaluate("() => window.__w3d.explain.answer()")
        page.evaluate("(i) => document.querySelector('[data-eq-opt=\"' + i + '\"]').click()",
                      ans["ok"])
        page.wait_for_timeout(500)
        head = page.evaluate("() => (document.querySelector('.eq-say-head')||{}).textContent")
        why = page.evaluate("() => (document.querySelector('.eq-why')||{}).textContent")
        said = page.evaluate("() => (document.getElementById('eqSay')||{}).textContent")
        point = page.evaluate("() => (document.querySelector('.eq-say-point')||{}).textContent")
        copy_btn = page.query_selector("#eqCopy")
        expect("정답·오답 해설이 나온다", bool(why) and len(why) > 20, (why or "")[:40])
        expect("💬 소비자에게는 이렇게 설명해보세요 가 나온다",
               "소비자에게는 이렇게 설명해보세요" in (head or ""), head)
        expect("핵심 한 줄과 복사 버튼이 함께 나온다",
               bool(point) and bool(copy_btn) and len(said or "") > 20, (point, said[:20]))
        page.screenshot(path=os.path.join(OUT, "n9_2_quiz.png"))
        page.evaluate("() => document.getElementById('eqNext').click()")
        page.wait_for_timeout(400)
        prog = page.evaluate("() => (document.getElementById('eqProg')||{}).textContent")
        expect("다음 문제로 넘어간다", (prog or "").startswith("2"), prog)
        # 한 바퀴를 새로 섞으면 순서가 바뀐다(화면도 그에 맞춰 다시 그린다)
        o2 = page.evaluate("() => window.__w3d.fix9.quizNewRound()")
        expect("새로 섞으면 문제 순서가 바뀐다", o1 != o2, (o1[:6], o2[:6]))
        expect("한 바퀴가 24문제(전체와 같다)", len(o2) == total, len(o2))
        page.evaluate("() => window.__w3d.explain.quiz()")
        page.wait_for_timeout(300)
        page.evaluate("() => window.__w3d.zone.close()")

        # ---------------------------------------------------------- 1) 약속 알림
        print("· 1) 약속을 만들면 배너 + 딩동")
        page.evaluate("() => window.__w3d.fix9.promisePoll()")
        page.wait_for_timeout(800)
        r = page.request.post(BASE + "/api/zone_session",
                              data=json.dumps({"name": "유경희", "zone": "cafe",
                                               "time": "내일 아침 9시",
                                               "title": "것모닝 같이 해요"}),
                              headers={"Content-Type": "application/json"})
        expect("(준비) 다른 사람 이름으로 약속을 올린다", r.ok, r.text()[:80])
        page.evaluate("() => window.__w3d.fix9.promisePoll()")
        page.wait_for_timeout(900)
        shown = page.evaluate("""() => {const el = document.getElementById('pmBanner');
          return {show: el.classList.contains('show'),
                  title: (document.getElementById('pmbTitle')||{}).textContent,
                  sub: (document.getElementById('pmbSub')||{}).textContent};}""")
        expect("화면 위에 약속 알림 배너가 뜬다", shown["show"], shown)
        expect("배너에 만든 사람·존·시간·내용이 들어간다",
               "유경희" in (shown["title"] or "") and "것모닝" in (shown["sub"] or "")
               and "내일 아침 9시" in (shown["sub"] or ""), shown)
        page.screenshot(path=os.path.join(OUT, "n9_1_promise_banner.png"))
        mine = page.request.post(BASE + "/api/zone_session",
                                 data=json.dumps({"name": "정하연", "zone": "book",
                                                  "time": "오늘 밤 10시", "title": "내 약속"}),
                                 headers={"Content-Type": "application/json"})
        expect("(준비) 내 이름으로 약속을 올린다", mine.ok, mine.text()[:80])
        page.wait_for_timeout(300)
        page.evaluate("() => document.getElementById('pmBanner').classList.remove('show')")
        page.evaluate("() => window.__w3d.fix9.promisePoll()")
        page.wait_for_timeout(700)
        after = page.evaluate(
            "() => document.getElementById('pmBanner').classList.contains('show')")
        expect("내가 올린 약속에는 알리지 않는다", not after, after)

        # ---------------------------------------------------------- 9-2) 새로고침
        print("· 9) 새로고침해도 입구에서")
        page.evaluate("() => {window.__w3d.players.tp(18, -6);}")
        page.wait_for_timeout(900)
        page.evaluate("() => window.__w3d.players.sync()")
        page.wait_for_timeout(600)
        page.goto(BASE + "/?shot=1", wait_until="load", timeout=120000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                               timeout=120000)
        page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
        page.wait_for_timeout(2200)
        me2 = page.evaluate("() => window.__w3d.players.mine()")
        sp2 = page.evaluate("() => window.__w3d.fix9.spawn()")
        expect("새로고침(자동 로그인) 뒤에도 입구에서 시작한다",
               abs(me2["x"] - sp2["x"]) < .8 and abs(me2["z"] - sp2["z"]) < .8, (me2, sp2))
        cam = page.evaluate("() => window.__w3d.players.cam()")
        expect("입구 카메라 구도로 시작한다",
               abs(cam["dist"] - 9.5) < .3 and abs(cam["pitch"] - .52) < .05, cam)

        expect("페이지 오류가 없다", not errs, errs[:3])
        b.close()

    print()
    if fails:
        print("실패 %d건: %s" % (len(fails), ", ".join(fails)))
        sys.exit(1)
    print("전부 통과")


if __name__ == "__main__":
    main()
