"""📖 책읽기존 점검 — 13권 목록·낭독 문단·마이크 따라 읽기·10분 도장 (헤드리스 크롬, 아이폰 390×844).

확인하는 것
  1. 책읽기존을 열면 13권이 모두 보이고, 책을 고르면 제목·저자·문단이 바뀌는지
  2. 책마다 6문단 이상, 문단이 10분을 채울 만큼 충분한 분량인지 (책당 1,200자 이상)
  3. 낭독 UI — 🎙️ 시작 / ⏮ 이전 / ⏭ 다음 · 어절 하이라이트 · 70% 자동 넘김
  4. 오늘 읽은 시간이 쌓이고 600초에서 '책 읽기' 도장이 자동으로 찍히는지 (KST 하루 저장)
  5. 마이크 폴백(음성인식 없는 브라우저)에서 소리 크기로 시간이 쌓이는지
  6. 마이크 권한이 거절돼도 시트·자리 타이머가 그대로 동작하는지
  7. 콘솔·페이지 오류 0건 + 시트 스크린샷(bench/results/book_sheet.png)

실행: sh bench/book_zone.sh
"""
import sys
import time

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5063"
NAME = "책점검이"
FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 3,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}

GL = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
FAKE_MIC = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"]

COUNT = """() => ({
  chips: document.querySelectorAll('[data-bk]').length,
  title: document.getElementById('sheetTitle').textContent,
  body: document.getElementById('sheetBody').innerText,
})"""

INFO = "() => window.__w3d.book.list()"


def enter(page):
    page.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true", timeout=90000)
    page.fill("#nameInput", NAME)
    page.click("#enterBtn")
    page.wait_for_function(
        "() => !document.getElementById('startScrim').classList.contains('open')", timeout=60000)


def run():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=GL + FAKE_MIC)
        ctx = b.new_context(**IPHONE)
        ctx.grant_permissions(["microphone"], origin=BASE)
        page = ctx.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
        page.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)

        t0 = time.time()
        enter(page)
        print("입장까지: %.2fs" % (time.time() - t0))

        print("\n== 1) 책읽기존 — 13권 목록")
        page.evaluate("() => window.__w3d.zone.open('book')")
        page.wait_for_selector("#bkShelf", timeout=8000)
        info = page.evaluate(COUNT)
        books = page.evaluate(INFO)
        print("  제목: %s · 칩 %d개" % (info["title"], info["chips"]))
        expect("시트 제목이 📖 책읽기존", "책읽기존" in info["title"], info["title"])
        expect("책 13권이 모두 칩으로 보임", info["chips"] == 13, info["chips"])
        expect("도서 목록 13권", len(books) == 13, len(books))
        want = ["카피캣", "당신이라는 1인 기업", "더러운 장이 병을 만든다", "물속에 든 염소",
                "더불어 사는 자본주의", "암웨이 스토리", "컴패셔닛 캐피털리즘", "하우스홀드 골드",
                "부자 아빠 가난한 아빠", "꿈꾸는 다락방", "믿는 대로 된다", "심플리 리치", "파이프라인 우화"]
        titles = [x["title"] for x in books]
        for w in want:
            expect("목록에 '%s'" % w, any(w in t for t in titles), titles)
        print("  칩: " + " / ".join(titles))

        print("\n== 2) 책마다 — 제목·저자·문단 렌더와 분량")
        for i, bk in enumerate(books):
            r = page.evaluate("(i) => { window.__w3d.book.pick(i);"
                              " const b = window.__w3d.book;"
                              " const e = document.getElementById('bkPara');"
                              " return {sel: b.sel(), para: b.para(),"
                              "  title: document.getElementById('bkTitle').textContent,"
                              "  sub: document.getElementById('bkSub').textContent,"
                              "  no: document.getElementById('bkNo').textContent,"
                              "  words: e.querySelectorAll('.bk-w').length,"
                              "  text: e.innerText.slice(0,80)}; }", i)
            ok = (r["sel"] == i and r["title"] == bk["title"] and r["words"] > 20
                  and r["no"].startswith("1 /"))
            print("  %2d. %-16s 문단 %d개 %5d자 · 어절 %3d · %s"
                  % (i + 1, bk["title"], bk["lines"], bk["chars"], r["words"], r["sub"][:34]))
            expect("%s 선택·첫 문단 표시" % bk["title"], ok, r)
            expect("%s 문단 6개 이상" % bk["title"], bk["lines"] >= 6, bk["lines"])
            expect("%s 분량 1,200자 이상" % bk["title"], bk["chars"] >= 1200, bk["chars"])
            expect("%s 저자 표시" % bk["title"], len(r["sub"]) > 3, r["sub"])
        expect("마이크·이전·다음 버튼 있음",
               page.evaluate("() => !!document.getElementById('bkMic')"
                             " && !!document.getElementById('bkPrev')"
                             " && !!document.getElementById('bkNext')"))
        expect("오늘 읽은 시간 표시", "오늘 읽은 시간" in page.evaluate("() => document.getElementById('sheetBody').innerText"))
        expect("자리 타이머(기존)도 그대로", page.evaluate("() => !!document.getElementById('ztClock')"))

        print("\n== 3) 문단 이동 · 70% 따라 읽기")
        page.evaluate("() => { window.__w3d.book.pick(0); }")
        r = page.evaluate("() => { const b = window.__w3d.book; b.go(1); const a = b.para();"
                          " b.go(-1); return {fwd: a, back: b.para(),"
                          " no: document.getElementById('bkNo').textContent}; }")
        expect("⏭ 다음 문단 → 2번째", r["fwd"] == 1, r)
        expect("⏮ 이전 문단 → 1번째", r["back"] == 0, r)
        expect("문단 표시 '1 / n'", r["no"].startswith("1 /"), r["no"])

        # 절반만 읽으면 하이라이트는 되지만 넘어가지는 않는다
        r = page.evaluate("""() => {
          const b = window.__w3d.book;
          const words = b.lines()[0].split(' ');
          const said = words.slice(0, Math.ceil(words.length * 0.5)).join(' ');
          const heard = b.hear(said);
          return {m: b.match(said), matched: heard.matched, para: heard.para,
                  ratioTxt: document.getElementById('bkRatio').textContent,
                  rec: b.recText()};
        }""")
        print("  50%% 읽음 → 매칭 %d/%d · 하이라이트 %d개 · 문단 %d"
              % (r["m"]["found"], r["m"]["total"], r["matched"], r["para"]))
        expect("절반 읽으면 어절이 초록으로 표시", r["matched"] >= 4, r["matched"])
        expect("절반에서는 다음 문단으로 넘어가지 않음", r["para"] == 0, r["para"])
        expect("인식 문구 표시", "인식 중" in r["rec"], r["rec"])

        # 실제로 읽은 것처럼: 앞 80% 어절을 그대로 인식시키면 다음 문단으로 넘어간다
        r = page.evaluate("""() => {
          const b = window.__w3d.book; b.pick(0);
          const words = b.lines()[0].split(' ');
          const said = words.slice(0, Math.ceil(words.length * 0.8)).join(' ') + ' 어 디까지나';
          const m = b.match(said);
          const heard = b.hear(said);
          return {m: m, para: heard.para,
                  no: document.getElementById('bkNo').textContent};
        }""")
        print("  80%% 읽음 → 매칭 %d/%d (%.0f%%) · 문단 %s"
              % (r["m"]["found"], r["m"]["total"], r["m"]["ratio"] * 100, r["no"]))
        expect("어절 70% 이상 매칭", r["m"]["ratio"] >= 0.7, r["m"])
        expect("70% 읽으면 다음 문단으로 자동", r["para"] == 1, r["para"])

        r = page.evaluate("""() => {
          const b = window.__w3d.book;
          const said = '오늘은 날씨가 좋아서 산책을 했습니다';
          return {m: b.match(said), matched: b.matched()};
        }""")
        expect("관계없는 말에는 진행이 안 됨", r["m"]["ratio"] < 0.7, r["m"])

        print("\n== 4) 마이크 따라 읽기 — 음성인식이 없으면 소리 크기로 폴백")
        page.evaluate("() => { const b = window.__w3d.book; b.pick(6); b.reset(); }")
        page.evaluate("() => window.__w3d.book.micStart()")
        page.wait_for_timeout(1200)
        m1 = page.evaluate("() => window.__w3d.book.mic()")
        print("  시작 직후: %r" % (m1,))
        expect("마이크가 켜짐", m1["on"], m1)
        # 헤드리스 크로미움은 음성인식 서비스가 없어 결과가 안 온다 → 10초 뒤 소리 크기로 바뀐다
        for _ in range(24):
            m1 = page.evaluate("() => window.__w3d.book.mic()")
            if m1["mode"] == "fb":
                break
            page.wait_for_timeout(500)
        print("  전환 뒤: %r" % (m1,))
        expect("음성인식이 안 되면 소리 크기 폴백(fb)", m1["mode"] == "fb", m1)
        expect("폴백에서도 마이크는 켜져 있음", m1["on"] and m1["stream"], m1)
        page.wait_for_timeout(3500)
        m2 = page.evaluate("""() => { const b = window.__w3d.book;
          return {mic: b.mic(), sec: b.sec(), clock: b.clock(),
                  btn: document.getElementById('bkMic').textContent,
                  rec: document.getElementById('bkRec').textContent}; }""")
        print("  소리 감지: 레벨 %d%% · 오늘 %s" % (m2["mic"]["level"], m2["clock"]))
        expect("소리가 들리면 시간이 쌓임", m2["sec"] >= 1, m2)
        expect("버튼이 '⏸ 잠시 멈춤'", "잠시 멈춤" in m2["btn"], m2["btn"])
        page.evaluate("() => window.__w3d.book.micStop()")
        m3 = page.evaluate("() => window.__w3d.book.mic()")
        expect("멈추면 마이크가 꺼짐", not m3["on"], m3)

        page.evaluate("() => { const s = document.getElementById('sheet'); s.scrollTop = 0; }")
        page.wait_for_timeout(300)
        page.screenshot(path="bench/results/book_sheet.png", animations="disabled", timeout=60000)
        page.evaluate("""() => { const s = document.getElementById('sheet');
          const el = document.getElementById('bkMic'); if (el) s.scrollTop = el.offsetTop - 10; }""")
        page.wait_for_timeout(300)
        page.screenshot(path="bench/results/book_sheet_mic.png", animations="disabled", timeout=60000)
        print("  스크린샷: bench/results/book_sheet.png · bench/results/book_sheet_mic.png")

        print("\n== 5) 오늘 읽은 시간 → 10분 도장")
        r0 = page.evaluate("() => { const b = window.__w3d.book; b.reset(); return b.sec(); }")
        expect("초기화하면 0초", r0 == 0, r0)
        r1 = page.evaluate("() => { const b = window.__w3d.book; b.addSec(300);"
                           " return {sec: b.sec(), done: b.done(), clock: b.clock()}; }")
        expect("5분에서는 아직 도장 없음", r1["sec"] >= 300 and not r1["done"], r1)
        print("  5분: %s" % r1["clock"])
        r2 = page.evaluate("() => { const b = window.__w3d.book; b.addSec(300);"
                           " return {sec: b.sec(), done: b.done(), clock: b.clock(),"
                           "  toast: document.getElementById('toast').textContent,"
                           "  stamp: window.__w3d.check.look().checked}; }")
        print("  10분: %s · 도장 %s · 토스트 %r" % (r2["clock"], r2["done"], r2["toast"]))
        expect("600초에서 책 읽기 도장 체크", r2["done"] and r2["sec"] >= 600, r2)
        expect("도장 안내 문구", "10분" in r2["toast"] and "도장" in r2["toast"], r2["toast"])
        expect("10코어 체크 수에 반영", r2["stamp"] >= 1, r2["stamp"])
        expect("시계에 완료 표시", "✅" in r2["clock"], r2["clock"])
        # 기기에 KST 하루 단위로 남는지
        saved = page.evaluate("""() => { const d = window.__w3d.check.kstDayKey();
          const v = localStorage.getItem('wezest3d.bookRead.' + d);
          return {day: d, val: v}; }""")
        print("  기기 저장: wezest3d.bookRead.%s = %s" % (saved["day"], saved["val"]))
        expect("오늘 날짜로 기기에 저장", saved["val"] is not None and float(saved["val"]) >= 600, saved)

        print("\n== 6) 시트를 닫으면 마이크도 꺼짐")
        page.evaluate("() => window.__w3d.book.micStart()")
        page.wait_for_timeout(600)
        page.evaluate("() => window.__w3d.zone.close()")
        page.wait_for_timeout(400)
        m4 = page.evaluate("() => window.__w3d.book.mic()")
        expect("시트 닫으면 마이크 정리", not m4["on"], m4)

        expect("오류 0건", not errs, errs[:4])
        b.close()

        print("\n== 7) 마이크 권한 거절 — 그래도 자리 타이머는 동작")
        b2 = p.chromium.launch(executable_path=CHROME, args=GL)
        ctx2 = b2.new_context(**IPHONE)          # 권한을 주지 않는다 = 거절
        page2 = ctx2.new_page()
        errs2 = []
        page2.on("pageerror", lambda e: errs2.append("pageerror:" + str(e)))
        page2.on("console", lambda m: errs2.append("console:" + m.text) if m.type == "error" else None)
        enter(page2)
        page2.evaluate("() => window.__w3d.zone.open('book')")
        page2.wait_for_selector("#bkShelf", timeout=8000)
        page2.evaluate("() => window.__w3d.book.micStart()")
        page2.wait_for_timeout(2500)
        r = page2.evaluate("""() => ({mic: window.__w3d.book.mic(),
          toast: document.getElementById('toast').textContent,
          open: document.getElementById('sheetScrim').classList.contains('open'),
          timer: !!document.getElementById('ztClock'),
          clock: window.__w3d.book.clock()})""")
        print("  상태: %r" % (r,))
        expect("권한 거절이면 마이크를 켜 두지 않음", not r["mic"]["on"], r["mic"])
        expect("안내 문구 표시", "마이크" in r["toast"], r["toast"])
        expect("시트는 그대로 열려 있음", r["open"], r)
        expect("자리 타이머 그대로 있음", r["timer"], r)
        expect("권한 거절 뒤에도 오류 0건", not errs2, errs2[:4])
        b2.close()

    print("\n" + ("실패 %d건: %s" % (len(FAIL), ", ".join(FAIL)) if FAIL else "전부 통과 ✓"))
    return 1 if FAIL else 0


sys.exit(run())
