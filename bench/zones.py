"""모든 존 시트 열기 점검 (헤드리스 크롬, 아이폰 크기).

확인하는 것
  1. 어떤 존을 눌러도 **기다리지 않고** 0ms 에 시트가 열리는지 (클릭 → .open)
  2. 캐시가 없는 첫 열기에서도 로딩 표시만 0ms 에 뜨고 곧 내용이 채워지는지
  3. 곧바로 다시 열면(캐시 있음) 내용까지 **즉시** 보이는지
  4. 모든 존을 여는 동안 콘솔·페이지 오류 0건
  5. 쓰기(후기·소원·약속·피드) 뒤에 새 내용이 바로 보이는지
  6. 존 안 가벼운 동작(기도하기)이 누르는 순간 반응하는지

실행: sh bench/zones.sh
"""
import sys
import time

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5062"
NAME = "존점검이"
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

# 존 이름 → (여는 방법, 시트 제목에 있어야 할 말, 내용에 있어야 할 말)
ZONES = [
    ("soop", "soop", "SOOP 미팅존", "오늘의 미팅 후기"),
    ("cafe", "open:cafe", "것모닝 카페", "것모닝 인증"),
    ("promo", "open:promo", "프로모션 게시판", "암웨이 프로모션"),
    ("event", "open:event", "이벤트존", "10코어 1등"),
    ("wish_tree", "open:wish_tree", "소원 트리", "소원 트리"),
    ("album", "album", "사진첩", "사진 올리기"),
    ("board", "board", "10코어 현황", "오늘의 상"),
    ("pv", "pv", "내 사업현황", "LOS MAP"),
    ("product", "product", "빅제품 진열", "이스프링"),
    ("shelf", "open:shelf", "제품 상담소", "amway.co.kr"),
    ("queen", "open:queen", "퀸쿡존", "오늘의 추천"),
    ("shop", "shop", "옷장", "보유 코인"),
    ("feed", "feed", "피드", "이번 달 피드"),
    ("rank", "rank", "순위", "오늘의 우수자"),
    ("promise", "promise", "약속 게시판", "올라온 약속"),
    ("book", "open:book", "책읽기존", "타이머"),
    ("audio", "open:audio", "음원듣기존", "오늘의 음원"),
    ("ride", "open:ride", "25센트 라이드", "타이머"),
    ("derma", "open:derma", "더마 아키텍트", "타이머"),
    ("reflexer", "open:reflexer", "리플렉서", "타이머"),
    ("consult", "open:consult", "상담존", "상담"),
    ("trust", "open:trust", "신뢰 쌓기존", "신뢰 쌓기"),
    ("consumer", "open:consumer", "소비자 관리존", "소비자 관리"),
    ("explain", "open:explain", "사업 설명존", "사업 설명"),
    ("mind", "open:mind", "마음 나눔방", "이름 없이"),
    ("sofa", "open:sofa", "중앙 소파", "여럿이 옹기종기"),
]

# 브라우저 안에서 시트를 열고 (a) 열리기까지 (b) 내용이 보이기까지를 잰다
MEASURE = """async ([how, clear]) => {
  const body = document.getElementById('sheetBody');
  const scrim = document.getElementById('sheetScrim');
  if (window.__w3d.zone.close) window.__w3d.zone.close();
  if (clear) window.__w3d.zc.clear();
  body.innerHTML = '';
  await new Promise(r => setTimeout(r, 20));
  const t0 = performance.now();
  if (how.startsWith('open:')) window.__w3d.zone.open(how.slice(5));
  else window.__w3d.zone[how]();
  const opened = scrim.classList.contains('open');
  const msOpen = performance.now() - t0;
  const loadingAtStart = !!body.querySelector('.sheet-loading');
  const lenAtStart = body.innerHTML.length;
  const deadline = performance.now() + 8000;
  while (performance.now() < deadline) {
    if (!body.querySelector('.sheet-loading') && body.innerHTML.length > 150) break;
    await new Promise(r => setTimeout(r, 16));
  }
  return {opened, msOpen, msContent: performance.now() - t0,
          lenAtStart, len: body.innerHTML.length,
          loadingAtStart, title: document.getElementById('sheetTitle').textContent,
          text: body.innerText.slice(0, 6000)};
}"""

# 쓰기 뒤: 시트를 열고 기대하는 글이 나타날 때까지 기다린다 (최대 6초)
WAIT_TEXT = """async ([how, want]) => {
  if (window.__w3d.zone.close) window.__w3d.zone.close();
  document.getElementById('sheetBody').innerHTML = '';
  await new Promise(r => setTimeout(r, 20));
  const t0 = performance.now();
  if (how.startsWith('open:')) window.__w3d.zone.open(how.slice(5));
  else window.__w3d.zone[how]();
  const msOpen = performance.now() - t0;
  const body = document.getElementById('sheetBody');
  const deadline = performance.now() + 6000;
  while (performance.now() < deadline) {
    if (body.innerText.includes(want)) break;
    await new Promise(r => setTimeout(r, 25));
  }
  return {msOpen, msShown: performance.now() - t0,
          seen: body.innerText.includes(want),
          text: body.innerText.slice(0, 600)};
}"""


def run():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME,
                              args=["--use-gl=angle", "--use-angle=swiftshader",
                                    "--enable-unsafe-swiftshader"])
        ctx = b.new_context(**IPHONE)
        page = ctx.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
        page.on("console", lambda m: errs.append("console:" + m.text)
                if m.type == "error" else None)

        t0 = time.time()
        page.goto(BASE + "/?manual=1", wait_until="load", timeout=90000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                               timeout=90000)
        print("첫 화면 준비: %.2fs" % (time.time() - t0))
        page.fill("#nameInput", NAME)
        page.click("#enterBtn")
        page.wait_for_function(
            "() => !document.getElementById('startScrim').classList.contains('open')",
            timeout=60000)
        print("입장까지: %.2fs" % (time.time() - t0))
        expect("입장 중 오류 없음", not errs, errs[:3])

        print("\n== 1) 존마다: 캐시 없이 열기 → 곧바로 다시 열기")
        worst_open, worst_warm = 0.0, 0.0
        for key, how, title_word, text_word in ZONES:
            cold = page.evaluate(MEASURE, [how, True])
            warm = page.evaluate(MEASURE, [how, False])
            worst_open = max(worst_open, cold["msOpen"], warm["msOpen"])
            worst_warm = max(worst_warm, warm["msContent"])
            print("  %-10s 열기 %5.1f/%5.1fms · 첫내용 %6.0fms · 다시열기 내용 %5.1fms %s"
                  % (key, cold["msOpen"], warm["msOpen"], cold["msContent"],
                     warm["msContent"], "" if warm["lenAtStart"] > 150 else "(로딩)"))
            expect("%s 시트 즉시 열림 (30ms)" % key,
                   cold["opened"] and warm["opened"]
                   and cold["msOpen"] < 30 and warm["msOpen"] < 30,
                   {"cold": cold["msOpen"], "warm": warm["msOpen"]})
            expect("%s 첫 내용 표시" % key, cold["len"] > 150, cold["len"])
            expect("%s 제목" % key, title_word in cold["title"], cold["title"])
            expect("%s 내용 확인" % key, text_word in cold["text"], cold["text"][:120])
            expect("%s 다시 열면 내용까지 즉시" % key,
                   warm["lenAtStart"] > 150 and not warm["loadingAtStart"]
                   and warm["msContent"] < 40,
                   {"lenAtStart": warm["lenAtStart"], "loading": warm["loadingAtStart"],
                    "ms": warm["msContent"]})
        print("  최대 열기 %.1fms · 다시 열기 최대 %.1fms" % (worst_open, worst_warm))
        expect("모든 존 열기가 30ms 이내", worst_open < 30, worst_open)
        expect("모든 존 다시 열기 내용까지 40ms 이내", worst_warm < 40, worst_warm)
        expect("존 점검 중 오류 없음", not errs, errs[:3])

        print("\n== 2) 쓰기 뒤 캐시 무효화 — 새 내용이 바로 보이는지")
        stamp = int(time.time())
        cases = [
            ("soop", "존점검 후기 %d" % stamp,
             "/api/review", {"zone": None},
             "oops"),
        ]
        # 후기
        text = "존점검 후기 %d" % stamp
        page.evaluate("""async (t) => { await fetch('/api/review', {method:'POST',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify({name:'%s', text:t})}); }""" % NAME, text)
        r = page.evaluate(WAIT_TEXT, ["soop", text])
        print("  후기: 열기 %.1fms · 표시 %.0fms" % (r["msOpen"], r["msShown"]))
        expect("새 후기가 SOOP 시트에 바로 보임", r["seen"], r["text"])

        # 소원
        wish = "존점검 소원 %d" % stamp
        page.evaluate("""async (t) => { await fetch('/api/wishes', {method:'POST',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify({name:'%s', text:t})}); }""" % NAME, wish)
        r = page.evaluate(WAIT_TEXT, ["open:wish_tree", wish])
        print("  소원: 열기 %.1fms · 표시 %.0fms" % (r["msOpen"], r["msShown"]))
        expect("새 소원이 트리에 바로 보임", r["seen"], r["text"])

        # 약속
        appt = "존점검 약속 %d" % stamp
        page.evaluate("""async (t) => { await fetch('/api/zone_session', {method:'POST',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify({name:'%s', zone:'audio', time:'지금', title:t})}); }"""
                       % NAME, appt)
        r = page.evaluate(WAIT_TEXT, ["promise", appt])
        print("  약속: 열기 %.1fms · 표시 %.0fms" % (r["msOpen"], r["msShown"]))
        expect("새 약속이 약속 게시판에 바로 보임", r["seen"], r["text"])

        # 피드
        page.evaluate("""async () => { await fetch('/api/feed', {method:'POST',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify({name:'%s', text:'존점검 피드', kind:'feed'})}); }""" % NAME)
        r = page.evaluate(WAIT_TEXT, ["feed", "존점검 피드"])
        print("  피드: 열기 %.1fms · 표시 %.0fms" % (r["msOpen"], r["msShown"]))
        expect("새 피드 글이 피드 시트에 바로 보임", r["seen"], r["text"])

        # 사진첩 (사진은 작은 1x1 PNG data URI)
        pix = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
               "AAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
        page.evaluate("""async (px) => { await fetch('/api/album', {method:'POST',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify({name:'%s', photo:px, caption:'존점검 사진'})}); }"""
                       % NAME, pix)
        r = page.evaluate(WAIT_TEXT, ["album", "존점검 사진"])
        print("  사진첩: 열기 %.1fms · 표시 %.0fms" % (r["msOpen"], r["msShown"]))
        expect("새 사진이 사진첩에 바로 보임", r["seen"], r["text"])

        print("\n== 3) 존 안 가벼운 동작 — 누르는 즉시 반응")
        r = page.evaluate("""async () => {
          if(window.__w3d.zone.close)window.__w3d.zone.close();
          window.__w3d.zc.drop('wishes');
          window.__w3d.zone.open('wish_tree');
          await new Promise(r=>setTimeout(r,800));
          const btn=document.querySelector('#sheetBody [data-pray]');
          if(!btn)return {ok:false, why:'기도 버튼 없음'};
          const before=btn.textContent;
          const t0=performance.now();
          btn.click();
          const ms=performance.now()-t0;
          const after=(document.querySelector('#sheetBody [data-pray]')||btn).textContent;
          return {ok:true, ms, before, after};
        }""")
        expect("기도하기 버튼이 즉시 바뀜", r.get("ok") and r["ms"] < 50
               and r["before"] != r["after"], r)

        r = page.evaluate("""async () => {
          if(window.__w3d.zone.close)window.__w3d.zone.close();
          window.__w3d.zc.drop('soopzone','soop');
          window.__w3d.zone.soop();
          await new Promise(r=>setTimeout(r,700));
          const t0=performance.now();
          document.getElementById('soopOn').click();
          const ms=performance.now()-t0;
          return {ms, text:document.getElementById('sheetBody').innerText.slice(0,400)};
        }""")
        expect("SOOP 참석 표시가 누르는 즉시 바뀜",
               r["ms"] < 50 and (NAME in r["text"]), r)

        print("\n== 4) 시트를 닫으면 늦게 온 응답이 다시 열지 않는다")
        r = page.evaluate("""async () => {
          window.__w3d.zc.clear();
          window.__w3d.zone.soop();          /* 캐시가 없어 뒤에서 받아 온다 */
          window.__w3d.zone.close();         /* 바로 닫음 */
          await new Promise(r => setTimeout(r, 2000));
          return {open: document.getElementById('sheetScrim').classList.contains('open'),
                  len: document.getElementById('sheetBody').innerHTML.length};
        }""")
        expect("닫은 시트가 저절로 다시 열리지 않음", not r["open"], r)

        page.evaluate("window.__w3d.zone.close()")
        page.screenshot(path="bench/results/zones.png", animations="disabled")
        expect("전체 오류 0건", not errs, errs[:5])
        ctx.close()
        b.close()


run()
print()
if FAIL:
    print("실패 %d건: %s" % (len(FAIL), ", ".join(FAIL[:12])))
    sys.exit(1)
print("전부 통과")
