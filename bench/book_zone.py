"""📖 책읽기존 점검 — 13권 목록·낭독 문단·마이크 따라 읽기·10분 도장 (헤드리스 크롬, 아이폰 390×844).

확인하는 것
  1. 책읽기존을 열면 13권이 모두 보이고, 책을 고르면 제목·저자·문단이 바뀌는지
  2. 책마다 6문단 이상, 문단이 10분을 채울 만큼 충분한 분량인지 (책당 1,200자 이상)
  3. 낭독 UI — 🎙️ 시작 / ⏮ 이전 / ⏭ 다음 · 어절 하이라이트 · 끝까지 읽어야 자동 넘김
     (80%·92%에서는 넘어가지 않고, 95% 또는 90%+마지막 어절을 읽으면 1초 완료 표시 뒤 넘어간다)
  4. 오늘 읽은 시간이 쌓이고 600초에서 '책 읽기' 도장이 자동으로 찍히는지 (KST 하루 저장)
  5. 마이크 폴백(음성인식 없는 브라우저)에서 소리 크기로 시간이 쌓이는지 + 소리 모드에서는
     시간이 지나도 저절로 넘어가지 않고 ⏭ 다음 문단을 누르라고 안내하는지
  6. 마이크 권한이 거절돼도 시트·자리 타이머가 그대로 동작하는지
  7. 독서존 하단 HUD 버튼이 📋 10코어 판 · 📖 책 선택 · 📺 TV 보기 순서이고
     📖 책 선택을 누르면 바로 따라 읽기 시트가 열리는지 (자리에 앉았을 때·서 있을 때)
  8. 콘솔·페이지 오류 0건 + 시트·HUD 스크린샷(bench/results/book_sheet.png · book_hud.png)

실행: sh bench/book_zone.sh
"""
import math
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

        print("\n== 3) 문단 이동 · 끝까지 읽어야 다음 문단")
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

        # 80% 읽음 — 예전에는 여기서 저절로 넘어갔다. 이제는 넘어가면 안 된다.
        r = page.evaluate("""() => {
          const b = window.__w3d.book; b.pick(0);
          const words = b.lines()[0].split(' ');
          const said = words.slice(0, Math.ceil(words.length * 0.8)).join(' ') + ' 어 디까지나';
          const m = b.match(said);
          const heard = b.hear(said);
          return {m: m, ok: b.doneRead(said), para: heard.para,
                  no: document.getElementById('bkNo').textContent};
        }""")
        print("  80%% 읽음 → 매칭 %d/%d (%.0f%%) · 다 읽음 %s · 문단 %s"
              % (r["m"]["found"], r["m"]["total"], r["m"]["ratio"] * 100,
                 r["ok"]["ok"], r["no"]))
        expect("어절 80% 이상 매칭", r["m"]["ratio"] >= 0.78, r["m"])
        expect("80%에서는 다 읽음 아님", not r["ok"]["ok"], r["ok"])
        expect("80%에서는 다음 문단으로 넘어가지 않음", r["para"] == 0, r["para"])

        # 92%까지 읽어도 마지막 어절을 안 읽었으면 넘어가지 않는다
        r = page.evaluate("""() => {
          const b = window.__w3d.book; b.pick(0);
          const words = b.lines()[0].split(' ');
          const said = words.slice(0, Math.ceil(words.length * 0.92)).join(' ');
          const m = b.match(said);
          const heard = b.hear(said);
          return {m: m, ok: b.doneRead(said), para: heard.para};
        }""")
        print("  92%% 읽음(마지막 어절 전) → 매칭 %.0f%% · 다 읽음 %s · 문단 %d"
              % (r["m"]["ratio"] * 100, r["ok"]["ok"], r["para"]))
        expect("92%에서도 마지막 어절을 안 읽었으면 안 넘어감",
               not r["ok"]["ok"] and r["para"] == 0, r)

        # 끝까지(100%) 읽으면 1초 완료 표시를 보여 주고 다음 문단으로 넘어간다
        r = page.evaluate("""() => {
          const b = window.__w3d.book; b.pick(0);
          b.micStart();
          const words = b.lines()[0].split(' ');
          const said = words.join(' ');
          const m = b.match(said);
          const heard = b.hear(said);
          return {m: m, ok: b.doneRead(said), para: heard.para, adv: b.adv()};
        }""")
        print("  끝까지 읽음 → 매칭 %.0f%% · 다 읽음 %s · 완료 표시 %s"
              % (r["m"]["ratio"] * 100, r["ok"]["ok"], r["adv"]))
        expect("끝까지 읽으면 다 읽음", r["ok"]["ok"], r["ok"])
        expect("바로 넘어가지 않고 완료 표시를 먼저 보여 줌",
               r["para"] == 0 and r["adv"]["pending"] and r["adv"]["doneClass"], r["adv"])
        expect("완료 안내 문구", "끝까지" in r["adv"]["rec"], r["adv"]["rec"])
        page.wait_for_timeout(1400)
        r2 = page.evaluate("""() => ({para: window.__w3d.book.para(),
          adv: window.__w3d.book.adv(),
          no: document.getElementById('bkNo').textContent,
          toast: document.getElementById('toast').textContent})""")
        print("  1.4초 뒤 → 문단 %s · 토스트 %r" % (r2["no"], r2["toast"]))
        expect("1초 완료 표시 뒤 다음 문단으로 넘어감", r2["para"] == 1, r2["para"])
        expect("넘어가면 완료 표시가 사라짐", not r2["adv"]["pending"] and not r2["adv"]["doneClass"], r2["adv"])
        page.evaluate("() => window.__w3d.book.micStop()")

        r = page.evaluate("""() => {
          const b = window.__w3d.book;
          const said = '오늘은 날씨가 좋아서 산책을 했습니다';
          return {m: b.match(said), matched: b.matched(), ok: b.doneRead(said)};
        }""")
        expect("관계없는 말에는 진행이 안 됨", r["m"]["ratio"] < 0.2 and not r["ok"]["ok"], r)

        print("\n== 3b) 2페이지부터 초록 인식 — 앞쪽 잡음 12어절이 먼저 와도")
        r = page.evaluate("""() => {
          const b = window.__w3d.book; b.pick(0); b.go(1);        /* 2페이지 */
          const junk = '음 그러니까 저기 아무튼 뭐랄까 잠깐만요 다시 한번 생각해 봤는데요 그래서 결국에는 오늘도 역시나';
          const w = b.lines()[1].split(' ');
          const said = junk + ' ' + w.slice(0, Math.ceil(w.length * 0.6)).join(' ');
          b.hear(said);
          const done = [...document.querySelectorAll('#bkPara .bk-w')]
                        .map(e => e.classList.contains('done'));
          return {junk: junk.split(' ').length, words: w.length, matched: b.matched(),
                  first: done[0], mid: done[Math.floor(w.length * 0.3)],
                  ratio: b.match(said).ratio, para: b.para()};
        }""")
        print("  잡음 %d어절 → 2페이지 %d어절 중 %d개 초록 · 매칭 %.0f%% · 첫어절 %s"
              % (r["junk"], r["words"], r["matched"], r["ratio"] * 100, r["first"]))
        expect("앞쪽 잡음이 12어절 이상", r["junk"] >= 12, r["junk"])
        expect("잡음 뒤에 읽은 2페이지가 초록으로 켜짐",
               r["matched"] >= math.ceil(r["words"] * 0.5), r["matched"])
        expect("2페이지 첫 어절부터 초록", bool(r["first"]) and bool(r["mid"]), r)
        expect("매칭 비율도 50% 이상", r["ratio"] >= 0.5, r["ratio"])

        # 띄어쓰기가 다르게 인식돼도(어절이 붙어서) 초록이 켜진다
        r = page.evaluate("""() => {
          const b = window.__w3d.book; b.pick(0); b.go(1);
          const w = b.lines()[1].split(' ');
          const pairs = [];
          for (let i = 0; i < w.length; i += 2) pairs.push(w[i] + (w[i + 1] || ''));
          const said = pairs.join(' ');
          b.hear(said);
          return {words: w.length, matched: b.matched(), ratio: b.match(said).ratio};
        }""")
        print("  띄어쓰기 붙은 인식 → %d/%d 어절 초록 · 매칭 %.0f%%"
              % (r["matched"], r["words"], r["ratio"] * 100))
        expect("띄어쓰기가 달라도 초록이 켜짐",
               r["matched"] >= math.ceil(r["words"] * 0.7), r["matched"])
        expect("띄어쓰기 달라도 매칭 70% 이상", r["ratio"] >= 0.7, r["ratio"])

        # 한 번 초록이 된 어절은 그 문단에 머무는 동안 유지된다
        r = page.evaluate("""() => {
          const b = window.__w3d.book; b.pick(0); b.go(1);
          const w = b.lines()[1].split(' ');
          b.hear(w.slice(0, 6).join(' '));
          const before = b.matched();
          b.hear('음 그러니까 저기 아무튼');        /* 인식이 흔들린 순간 */
          return {before: before, after: b.matched()};
        }""")
        print("  초록 %d개 → 잡음 인식 뒤에도 %d개" % (r["before"], r["after"]))
        expect("한 번 초록이 된 어절은 그 문단에서 유지",
               r["before"] >= 4 and r["after"] >= r["before"], r)

        print("\n== 3c) 문단이 바뀌면 이전 인식 세션을 끊고 새 세션으로 (iOS 재시작)")
        page.evaluate("""() => {
          window.__fakeSRs = [];
          window.__realSR = window.SpeechRecognition || window.webkitSpeechRecognition;
          class FakeSR {
            constructor(){this.lang='';this.continuous=false;this.interimResults=false;
              this.started=false;this.stopped=false;this.onresult=null;this.onend=null;
              this.onerror=null;window.__fakeSRs.push(this);}
            start(){this.started=true;}
            stop(){this.stopped=true;}
            abort(){this.stopped=true;}
            fire(text){
              const alt=[{transcript:text,confidence:1}];alt.isFinal=true;alt.length=1;
              const results=[alt];results.length=1;
              if(this.onresult)this.onresult({resultIndex:0,results:results});}
          }
          window.SpeechRecognition = window.webkitSpeechRecognition = FakeSR;
        }""")
        r = page.evaluate("""() => {
          const b = window.__w3d.book; b.pick(0); b.micStart();
          const sr0 = window.__fakeSRs[window.__fakeSRs.length - 1];
          sr0.fire(b.lines()[0].split(' ').slice(0, 6).join(' '));
          const p1 = b.matched();
          b.go(1);                                   /* 2페이지로 */
          const sr1 = window.__fakeSRs[window.__fakeSRs.length - 1];
          const w1 = b.lines()[1].split(' ');
          sr0.fire(w1.join(' '));                    /* 이전 세션이 늦게 도착 */
          const pOld = b.matched();
          sr1.fire(w1.slice(0, Math.ceil(w1.length * 0.6)).join(' '));
          const p2 = b.matched();
          return {n: window.__fakeSRs.length, p1: p1, pOld: pOld, p2: p2,
                  words: w1.length, stopped: !!sr0.stopped, same: sr0 === sr1,
                  mic: b.mic(), para: b.para()};
        }""")
        print("  1페이지 초록 %d · 인스턴스 %d개 · 이전 세션 멈춤 %s · 2페이지 초록 %d/%d"
              % (r["p1"], r["n"], r["stopped"], r["p2"], r["words"]))
        expect("1페이지 읽으면 초록", r["p1"] >= 4, r["p1"])
        expect("문단이 바뀌면 새 인스턴스로 다시 시작", r["n"] >= 2 and not r["same"], r)
        expect("이전 문단 인스턴스는 멈춤", r["stopped"], r)
        expect("이전 세션의 늦은 결과가 새 문단을 칠하지 않음", r["pOld"] == 0, r["pOld"])
        expect("새 세션 결과로 2페이지가 초록",
               r["p2"] >= math.ceil(r["words"] * 0.5), r["p2"])
        expect("문단이 바뀌어도 마이크는 계속 듣는 중",
               r["mic"]["on"] and r["mic"]["mode"] == "sr", r["mic"])

        # onend 로 끊겨도 같은 인스턴스를 재사용하지 않고, 초록·인식 결과는 유지
        page.evaluate("() => { const s = window.__fakeSRs[window.__fakeSRs.length - 1];"
                      " if (s.onend) s.onend(); }")
        page.wait_for_timeout(700)
        r2 = page.evaluate("""() => ({n: window.__fakeSRs.length,
          matched: window.__w3d.book.matched(), mic: window.__w3d.book.mic(),
          heard: window.__w3d.book.heard().length})""")
        print("  onend 뒤 → 인스턴스 %d개 · 초록 %d개 · 인식 %d자"
              % (r2["n"], r2["matched"], r2["heard"]))
        expect("onend 뒤에도 새 인스턴스로 이어짐", r2["n"] > r["n"], r2["n"])
        expect("onend 재시작 뒤에도 초록 유지", r2["matched"] >= r["p2"], r2)
        expect("onend 재시작이 fallback 으로 떨어지지 않음", r2["mic"]["mode"] == "sr", r2["mic"])
        page.evaluate("""() => { window.__w3d.book.micStop();
          window.SpeechRecognition = window.webkitSpeechRecognition = window.__realSR; }""")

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

        # 소리 크기 모드 — 시간이 아무리 지나도 저절로 넘어가지 않는다
        r = page.evaluate("""() => { const b = window.__w3d.book;
          const before = b.para(), need = b.need();
          const t = b.fbTick(need + 10);      /* 이 문단을 다 읽고도 남을 만큼 */
          return {before: before, need: need, t: t, para: b.para(), adv: b.adv()}; }""")
        print("  소리 모드 %d초(필요 %d초) → 문단 %d · %r"
              % (r["need"] + 10, r["need"], r["para"], r["t"]["rec"]))
        expect("소리 모드에서는 다 읽어도 저절로 넘어가지 않음",
               r["para"] == r["before"], r)
        expect("다 읽으면 ⏭ 다음 문단을 누르라고 안내",
               "다음 문단" in r["t"]["rec"], r["t"]["rec"])
        expect("진행률 100%", r["t"]["prg"] == "100%", r["t"]["prg"])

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

        print("\n== 7) 독서존 HUD — 📋 10코어 판 · 📖 책 선택 · 📺 TV 보기")
        HUD = """() => ({
          zone: document.getElementById('hudZone').innerText.trim(),
          btns: [...document.querySelectorAll('#hudActions button')]
                  .map(b => b.textContent.trim()),
          open: document.getElementById('sheetScrim').classList.contains('open'),
          title: document.getElementById('sheetTitle').textContent,
          shelf: !!document.getElementById('bkShelf'),
        })"""
        WANT = ["📋 10코어 판", "📖 책 선택", "📺 TV 보기"]

        # (a) 책읽기존 자리에 앉았을 때
        page.evaluate("() => window.__w3d.zone.close()")
        r = page.evaluate("""() => { window.__w3d.seat.stand();
          const b = window.__w3d.seat.list().filter(x => x.timer === 'book');
          if (b.length) window.__w3d.seat.sit(b[0].i);
          return {n: b.length, zone: b.length ? b[0].zone : ''}; }""")
        page.wait_for_function(
            "() => document.getElementById('hudZone').innerText.includes('독서')", timeout=8000)
        h = page.evaluate(HUD)
        print("  앉은 자리 %d개(%s) → HUD %s · %s"
              % (r["n"], r["zone"], h["zone"], " / ".join(h["btns"])))
        expect("책읽기존에 책 자리가 있음", r["n"] >= 1, r)
        expect("앉으면 HUD 존 표시가 독서존", "독서" in h["zone"], h["zone"])
        expect("앉았을 때 버튼 순서 10코어 판 · 책 선택 · TV 보기",
               h["btns"] == WANT, h["btns"])

        # 📖 책 선택을 실제로 눌러 따라 읽기 시트가 열리는지
        page.click("#hudActions button:nth-child(2)", timeout=8000)
        page.wait_for_selector("#bkShelf", timeout=8000)
        h2 = page.evaluate(HUD)
        print("  📖 책 선택 누름 → 시트 %r · 책 칩 %d개"
              % (h2["title"], page.evaluate("() => document.querySelectorAll('[data-bk]').length")))
        expect("📖 책 선택을 누르면 따라 읽기 시트가 열림",
               h2["open"] and "책읽기존" in h2["title"] and h2["shelf"], h2)
        expect("시트에 13권 목록이 보임",
               page.evaluate("() => document.querySelectorAll('[data-bk]').length") == 13)
        page.evaluate("() => window.__w3d.zone.close()")

        # (b) 자리에서 일어나 독서존 안에 서 있을 때
        r = page.evaluate("""() => { window.__w3d.seat.stand();
          window.__w3d.players.tp(-27.2 * 98 / 66, 18 * 98 / 66);
          return window.__w3d.players.mine(); }""")
        page.wait_for_function(
            "() => document.getElementById('hudZone').innerText.includes('독서')", timeout=8000)
        h = page.evaluate(HUD)
        print("  서 있음 → HUD %s · %s" % (h["zone"], " / ".join(h["btns"])))
        expect("독서존에 서 있어도 HUD 존 표시가 독서존", "독서" in h["zone"], h["zone"])
        expect("서 있을 때 버튼 순서 10코어 판 · 책 선택 · TV 보기",
               h["btns"] == WANT, h["btns"])

        # HUD 스크린샷 — 📖 책 선택 버튼이 보이는 화면
        page.screenshot(path="bench/results/book_hud.png", animations="disabled", timeout=60000)
        print("  스크린샷: bench/results/book_hud.png")

        # 다른 곳에서는 그대로여야 한다 (독서존 밖 = 중앙 광장)
        page.evaluate("() => window.__w3d.players.tp(0, 0)")
        page.wait_for_function(
            "() => document.getElementById('hudZone').innerText.includes('중앙')", timeout=8000)
        h = page.evaluate(HUD)
        print("  중앙 광장 → HUD %s · %s" % (h["zone"], " / ".join(h["btns"])))
        expect("독서존 밖에서는 책 선택 버튼 없음", "📖 책 선택" not in h["btns"], h["btns"])

        print("\n== 7b) 상담존 HUD — 📋 10코어 판 · 💬 스폰서님과 상담하기만")
        CONSULT = ["📋 10코어 판", "💬 스폰서님과 상담하기"]
        page.evaluate("() => { window.__w3d.seat.stand();"
                      " window.__w3d.players.tp(-27.2 * 98 / 66, 11.2 * 98 / 66); }")
        page.wait_for_function(
            "() => document.getElementById('hudZone').innerText.includes('상담존')", timeout=8000)
        h = page.evaluate(HUD)
        print("  서 있음 → HUD %s · %s" % (h["zone"], " / ".join(h["btns"])))
        expect("상담존에 서면 HUD 존 표시가 상담존", "상담존" in h["zone"], h["zone"])
        expect("상담존 버튼은 10코어 판 · 스폰서님과 상담하기 뿐", h["btns"] == CONSULT, h["btns"])
        for bad in ["약속", "소원 트리", "한마디"]:
            expect("상담존에 '%s' 버튼 없음" % bad,
                   not any(bad in x for x in h["btns"]), h["btns"])

        page.click("#hudActions button:nth-child(2)", timeout=8000)
        page.wait_for_function(
            "() => document.getElementById('sheetScrim').classList.contains('open')", timeout=8000)
        h2 = page.evaluate("""() => ({title: document.getElementById('sheetTitle').textContent,
          text: document.getElementById('sheetBody').innerText.slice(0, 300)})""")
        print("  💬 스폰서님과 상담하기 누름 → 시트 %r" % h2["title"])
        expect("상담하기를 누르면 상담존 시트가 열림",
               "상담존" in h2["title"] and "스폰서" in h2["text"], h2)
        page.evaluate("() => window.__w3d.zone.close()")

        r = page.evaluate("""() => { const s = window.__w3d.seat.list()
            .filter(x => x.zone === '상담존');
          if (s.length) window.__w3d.seat.sit(s[0].i);
          return {n: s.length}; }""")
        page.wait_for_function(
            "() => document.getElementById('hudZone').innerText.includes('상담')", timeout=8000)
        page.wait_for_timeout(300)
        hs = page.evaluate(HUD)
        print("  상담존 의자 %d개 · 앉아서 → %s" % (r["n"], " / ".join(hs["btns"])))
        expect("상담존에 의자가 있음", r["n"] >= 1, r)
        expect("상담존 의자에 앉아도 버튼 2개만", hs["btns"] == CONSULT, hs["btns"])
        page.evaluate("() => { window.__w3d.seat.stand();"
                      " window.__w3d.players.tp(-0.2 * 98 / 66, 16.6 * 98 / 66); }")
        page.wait_for_function(
            "() => document.getElementById('hudZone').innerText.includes('제품')", timeout=8000)
        hp = page.evaluate(HUD)
        print("  Amway 제품 상담소 → HUD %s · %s" % (hp["zone"], " / ".join(hp["btns"])))
        expect("Amway 제품 상담소는 영향 없음(기본 버튼)",
               hp["btns"] == ["📋 10코어 판", "🤝 약속", "🎄 소원 트리", "💬 한마디"], hp["btns"])
        expect("제품 상담소에 상담하기 버튼 없음",
               "스폰서님과 상담하기" not in " ".join(hp["btns"]), hp["btns"])

        print("\n== 7d) 소비자 관리존 — 💌 소비자에게 연락하기 · 멘트 칩 · 카톡 체크")
        CONS = ["📋 10코어 판", "💌 소비자에게 연락하기"]
        page.evaluate("() => { window.__w3d.zone.close(); window.__w3d.seat.stand();"
                      " window.__w3d.players.tp(8.5 * 98 / 66, 17.2 * 98 / 66); }")
        page.wait_for_function(
            "() => document.getElementById('hudZone').innerText.includes('소비자')", timeout=8000)
        page.wait_for_timeout(300)
        h = page.evaluate(HUD)
        print("  HUD %s · %s" % (h["zone"], " / ".join(h["btns"])))
        expect("소비자 관리존 HUD 존 표시", "소비자" in h["zone"], h["zone"])
        expect("소비자 관리존 버튼이 2개만", h["btns"] == CONS, h["btns"])
        for bad in ["약속", "소원 트리", "한마디"]:
            expect("소비자 관리존에 '%s' 버튼 없음" % bad,
                   not any(bad in x for x in h["btns"]), h["btns"])

        page.click("#hudActions button:nth-child(2)", timeout=8000)
        page.wait_for_selector("#cnText", timeout=8000)
        c = page.evaluate("""() => ({title: document.getElementById('sheetTitle').textContent,
          chips: [...document.querySelectorAll('[data-cn-tpl]')].map(b => b.textContent.trim()),
          text: document.getElementById('cnText').value,
          confirm: !!document.getElementById('cnConfirm'),
          checkBtn: !!document.getElementById('zoneCheckBtn')})""")
        print("  시트 %r · 멘트 칩 %d개: %s"
              % (c["title"], len(c["chips"]), " / ".join(c["chips"])))
        expect("소비자 관리존 시트 열림", "소비자" in c["title"], c["title"])
        expect("멘트 칩 5종 이상", len(c["chips"]) >= 5, c["chips"])
        for want in ["안부", "약속", "제품", "리필", "프로모션", "체험"]:
            expect("멘트 칩에 '%s'" % want, any(want in x for x in c["chips"]), c["chips"])
        expect("기본 본문이 채워짐", "안녕하세요" in c["text"], c["text"][:60])
        expect("'소비자 관리 체크' 확인 버튼 있음", c["confirm"], c)
        expect("기본 체크 버튼 대신 카톡 확인 버튼", not c["checkBtn"], c)

        page.evaluate("""() => { const b = [...document.querySelectorAll('[data-cn-tpl]')]
            .find(x => x.textContent.includes('약속')); if (b) b.click(); }""")
        t = page.evaluate("() => document.getElementById('cnText').value")
        expect("☕ 약속 잡기 멘트로 바뀜", "약속" in t or "차 한잔" in t, t[:80])

        page.fill("#cnName", "김소비")
        page.evaluate("() => { const e = document.getElementById('cnName');"
                      " e.dispatchEvent(new Event('change', {bubbles: true})); }")
        t = page.evaluate("() => document.getElementById('cnText').value")
        expect("이름을 넣으면 '김소비 님'으로 시작", t.startswith("김소비 님"), t[:40])

        page.click("#cnCopy", timeout=8000)
        page.wait_for_timeout(400)
        cr = page.evaluate("""() => ({status: document.getElementById('cnStatus').textContent,
          shown: getComputedStyle(document.getElementById('cnConfirmRow')).display !== 'none'})""")
        print("  복사 뒤 상태 %r · 확인 줄 %s" % (cr["status"][:44], cr["shown"]))
        expect("복사 안내가 뜨", len(cr["status"]) > 5, cr["status"])
        if not cr["shown"]:
            page.evaluate("() => { document.getElementById('cnConfirmRow').style.display = ''; }")
        before = page.evaluate("() => window.__w3d.check.look().checked")
        page.evaluate("() => document.getElementById('cnConfirm').click()")
        page.wait_for_timeout(400)
        done = page.evaluate("""() => ({n: window.__w3d.check.look().checked,
          toast: document.getElementById('toast').textContent})""")
        print("  체크 뒤 도장 %s → %s · 토스트 %r" % (before, done["n"], done["toast"][:40]))
        expect("카톡 발송 체크로 소비자 관리 도장",
               done["n"] > before or "소비자 관리" in done["toast"], done)
        page.evaluate("() => window.__w3d.zone.close()")

        expect("오류 0건", not errs, errs[:4])
        b.close()

        print("\n== 8) 마이크 권한 거절 — 그래도 자리 타이머는 동작")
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
