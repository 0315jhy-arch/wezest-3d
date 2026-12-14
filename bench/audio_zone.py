"""음원듣기존 점검 — 매일 바뀌는 오늘의 음원(KST) · 음원 목록 · BGM 자동 재생.

확인하는 것
  1. 페이지 오류 0건
  2. 오늘의 음원이 KST 날짜 기준으로 정해지고, 라운지 북쪽 스크린과 시트가 같은 곡
  3. 시트에 '오늘의 음원'과 '음원 목록'이 함께 뜨고, 목록 첫 줄이 오늘의 곡
  4. 목록에서 다른 곡을 누르면 그 곡으로 바뀌고 목록 표시도 따라감
  5. 분류 칩으로 목록을 거를 수 있음
  6. 입장하면 BGM이 켜지고, 끄기 버튼을 누르면 꺼지며 기억됨
  7. 클릭 없이(자동 로그인) 들어와 막힌 뒤 터치로 풀림
  7b. 첫 터치가 막혀도 리스너를 유지해 다음 터치에서 풀림 (iOS 자동재생 정책)
  7c. 자동 로그인으로 막힌 뒤 touchend·click 으로 풀림
  8. 스크린샷

실행: sh bench/audio_zone.sh
"""
import sys
import json

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5081"
NAME = "음원점검이"
FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


def load_ready(page, url):
    """3D 준비까지 기다린다. 바깥 CDN(three.js)이 한 번 나가떨어지면 다시 한 번 받는다.
    (load 이벤트는 CDN 이 느릴 때 늦게 오므로 domcontentloaded 를 기다리고, 진짜 기준은 __w3d.ready)"""
    for attempt in (1, 2):
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_function("() => (window.__w3d && window.__w3d.ready) === true", timeout=45000)
            return
        except Exception:
            if attempt == 2:
                raise
            print("     (다시 받기) 3D 모듈 재시도")


# iPhone Safari 처럼 play() 가 막히는 상황을 만든다 (init script 로 미리 심는다).
# window.__failNext 를 0 으로 내리면 그때부터는 진짜 재생된다.
PATCH_PLAY = """
(() => {
  const orig = HTMLMediaElement.prototype.play;
  window.__playCalls = 0;
  window.__failNext = 99;      /* 입장 BGM 부터 막힌 상태로 시작 */
  HTMLMediaElement.prototype.play = function () {
    window.__playCalls++;
    if (window.__failNext > 0) {
      window.__failNext--;
      return Promise.reject(new DOMException('blocked by test', 'NotAllowedError'));
    }
    try { return orig.apply(this, arguments); } catch (e) { return Promise.reject(e); }
  };
})();
"""

IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 3,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME, args=[
        "--use-gl=angle", "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    ctx = browser.new_context(**IPHONE)
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    load_ready(page, BASE + "/?manual=1")
    page.fill("#nameInput", NAME)

    print("[1] 입장 + BGM 자동 재생")
    page.click("#enterBtn")
    page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
    page.wait_for_timeout(2500)
    bgm = page.evaluate("() => window.__w3d.music.bgm()")
    print("     bgm:", json.dumps(bgm, ensure_ascii=False))
    expect("입장하면 BGM이 켜진다 (on=true)", bgm["on"] is True, bgm)
    expect("BGM 소리가 준비된다 (ready)", bgm["ready"] is True, bgm)

    print("[2] 오늘의 음원 (KST 기준)")
    today = page.evaluate("() => window.__w3d.music.today()")
    print("     today:", json.dumps(today, ensure_ascii=False))
    expect("음원이 36곡", today["len"] == 36, today["len"])
    expect("오늘의 곡이 정해진다", bool(today["id"]), today)
    expect("오늘의 곡에 분류가 있다", bool(today["cat"]), today)
    kst = page.evaluate("() => window.__w3d.check.kstDayKey()")
    print("     KST 날짜:", kst)

    print("[3] 음원듣기존 시트")
    page.evaluate("() => window.__w3d.zone.open('audio')")
    page.wait_for_function("() => document.querySelectorAll('[data-yt-row]').length > 0", timeout=30000)
    body = page.inner_text("#sheetBody")
    expect("'오늘의 음원'이 보인다", "오늘의 음원" in body)
    expect("'음원 목록'이 보인다", "음원 목록" in body)
    rows = page.evaluate("() => window.__w3d.music.list()")
    expect("목록에 36곡이 모두 있다", len(rows) == 36, len(rows))
    expect("목록 첫 줄이 오늘의 곡", rows[0]["i"] == today["pick"], (rows[0], today["pick"]))
    expect("목록 첫 줄이 선택 표시", rows[0]["sel"] is True, rows[0])
    cur = page.evaluate("() => window.__w3d.music.cur()")
    expect("시트 제목과 오늘의 곡이 같다", cur["id"] == today["id"], (cur, today))
    page.wait_for_timeout(4000)
    pl = page.evaluate("() => window.__w3d.music.player()")
    print("     player:", json.dumps(pl, ensure_ascii=False)[:300])
    expect("유튜브 플레이어 iframe 이 있다", pl["iframes"] >= 1, pl)
    page.screenshot(path="bench/results/audio_sheet.png")
    print("     스크린샷: bench/results/audio_sheet.png")
    page.evaluate("() => { const l = document.querySelector('.yt-list'); if (l) l.scrollIntoView({block:'center'}); }")
    page.wait_for_timeout(500)
    page.screenshot(path="bench/results/audio_list.png")
    print("     스크린샷: bench/results/audio_list.png")

    print("[4] 목록에서 골라 듣기")
    target = page.evaluate("() => { const l = window.__w3d.music.list();\n"
                           "  const i = l.findIndex(r => r.txt.indexOf('김민기의 Amway Insight') >= 0);\n"
                           "  return i < 0 ? -1 : l[i].i; }")
    expect("짧은 음원(18분)이 목록에 있다", target >= 0, target)
    page.evaluate("(i) => window.__w3d.music.play(i)", target)
    page.wait_for_timeout(1200)
    cur2 = page.evaluate("() => window.__w3d.music.cur()")
    expect("누른 곡으로 바뀐다", "김민기" in cur2["title"], cur2)
    rows2 = page.evaluate("() => window.__w3d.music.list()")
    expect("바뀐 곡이 목록에서 선택 표시", any(r["sel"] and r["i"] == target for r in rows2))

    print("[5] 분류 칩")
    n8 = page.evaluate("() => window.__w3d.music.rows('8STEP')")
    expect("8STEP 분류 = 3곡", n8 == 3, n8)
    nall = page.evaluate("() => window.__w3d.music.rows('전체')")
    expect("전체로 돌아오면 36곡", nall == 36, nall)

    print("[6] 재생 · 들은 시간 · BGM 잠시 멈춤")
    page.evaluate("() => window.__w3d.music.playVideo()")
    page.wait_for_timeout(6000)
    pl2 = page.evaluate("() => window.__w3d.music.player()")
    w0 = page.evaluate("() => window.__w3d.music.watched()")
    bgm3 = page.evaluate("() => window.__w3d.music.bgm()")
    err_code = (pl2.get("data") or {}).get("errorCode")
    print("     state:", pl2["state"], "watched:", w0, "errorCode:", err_code)
    if pl2["state"] == 1:
        expect("영상이 실제로 재생된다 (state=1)", True)
        expect("들어 두면 시간이 저절로 쌓인다", w0 >= 4, w0)
        expect("영상 재생 중 BGM은 잠시 멈춘다", bgm3["playing"] is False, bgm3)
        page.screenshot(path="bench/results/audio_playing.png")
        print("     스크린샷: bench/results/audio_playing.png")
        page.evaluate("() => window.__w3d.music.pauseVideo()")
        page.wait_for_timeout(1500)
        bgm4 = page.evaluate("() => window.__w3d.music.bgm()")
        expect("영상이 멈추면 BGM이 다시 나온다", bgm4["playing"] is True, bgm4)
    else:
        # 데이터센터 IP에서는 유튜브가 재생을 막는다(auth) — 임베드는 떠 있고 isPlayable=true.
        # 이 환경 밖(폰·PC)에서 실제로 들리는지는 눈으로 확인해야 한다.
        print("     (건너뜀) 이 환경에서는 유튜브가 재생을 막음 — errorCode=%r" % (err_code,))
        expect("임베드 플레이어가 재생 가능 상태로 떠 있다",
               bool((pl2.get("data") or {}).get("isPlayable")) is True, pl2.get("data"))

    print("[6b] 도장 기준(20분)")
    page.evaluate("() => window.__w3d.music.addWatched(1200)")
    w1 = page.evaluate("() => window.__w3d.music.watched()")
    expect("들은 시간이 쌓인다", w1 >= w0 + 1200, (w0, w1))

    print("[7] 클릭 없이 들어올 때(자동 로그인) — 자동재생 정책 경로")
    load_ready(page, BASE + "/")
    page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
    page.wait_for_timeout(2500)
    bgm5 = page.evaluate("() => window.__w3d.music.bgm()")
    print("     bgm:", bgm5)
    expect("클릭 없이 들어와도 BGM이 켜져 있는다", bgm5["on"] is True, bgm5)
    if bgm5["playing"] is False:
        # 브라우저가 자동 재생을 막은 상태 — 첫 터치로 다시 트는지 본다
        page.mouse.click(195, 500)
        page.wait_for_timeout(1500)
        bgm6 = page.evaluate("() => window.__w3d.music.bgm()")
        print("     첫 터치 뒤 bgm:", bgm6)
        expect("막혔을 때 첫 터치로 BGM이 다시 나온다", bgm6["playing"] is True, bgm6)
    else:
        expect("그때도 소리가 바로 나온다", True)

    print("[8] BGM 끄기 · 기억")
    page.evaluate("() => window.__w3d.music.bgmToggle()")
    page.wait_for_timeout(600)
    bgm2 = page.evaluate("() => window.__w3d.music.bgm()")
    expect("끄기 버튼으로 BGM이 꺼진다", bgm2["on"] is False and bgm2["playing"] is False, bgm2)
    expect("직접 끈 것을 기억한다", bgm2["userOff"] is True, bgm2)
    saved = page.evaluate("() => localStorage.getItem('wezest3d.bgmOff')")
    expect("기기에 'BGM 꺼짐'이 저장된다", saved == "1", saved)
    page.mouse.click(195, 500)
    page.wait_for_timeout(1200)
    bgm7 = page.evaluate("() => window.__w3d.music.bgm()")
    expect("직접 끈 뒤에는 터치해도 다시 틀지 않는다", bgm7["playing"] is False, bgm7)

    print("[9] 오류 점검")
    real = [e for e in errs if not any(k in e.lower() for k in
            ("youtube", "ytimg", "compute-pressure", "permissions policy"))]
    for e in real[:8]:
        print("     !", e)
    expect("페이지 오류 0건", len(real) == 0, real[:3])

    ctx.close()          # 3D 화면은 한 번에 하나만 띄운다(소프트웨어 GPU 메모리)

    print("[7b] 첫 터치가 막혀도 다음 터치에서 풀린다 (iOS 자동재생 정책)")
    ctx2 = browser.new_context(**IPHONE)
    px = ctx2.new_page()
    perr = []
    px.on("pageerror", lambda e: perr.append(str(e)))
    px.add_init_script(PATCH_PLAY)                    # 이 화면에서는 play() 가 계속 막힌다
    load_ready(px, BASE + "/")
    px.fill("#nameInput", NAME)
    px.click("#enterBtn")                             # 입장 손짓조차 막힌 상태
    px.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
    px.wait_for_timeout(1500)
    b0 = px.evaluate("() => window.__w3d.music.bgm()")
    print("     막힌 직후 bgm:", b0)
    expect("막혀도 BGM은 켜진 상태(on)", b0["on"] is True, b0)
    expect("자동 재생은 막혀 있다", b0["playing"] is False, b0)
    expect("다음 손짓을 기다리고 있다 (armed)", b0["armed"] is True, b0)
    expect("소리는 준비돼 있다 (ready)", b0["ready"] is True, b0)
    px.evaluate("() => { window.__failNext = 99; }")
    px.touchscreen.tap(195, 500)                      # 이 탭도 막힌다고 해 보자
    px.wait_for_timeout(900)
    b1 = px.evaluate("() => window.__w3d.music.bgm()")
    print("     첫 탭이 막힌 뒤 bgm:", b1)
    expect("첫 탭이 실패해도 계속 기다린다 (armed 유지)", b1["armed"] is True, b1)
    expect("첫 탭이 실패하면 아직 소리는 안 난다", b1["playing"] is False, b1)
    px.evaluate("() => { window.__failNext = 0; }")
    px.touchscreen.tap(195, 500)                      # 이제 풀리는 탭
    px.wait_for_timeout(1200)
    b2 = px.evaluate("() => window.__w3d.music.bgm()")
    print("     다음 탭 뒤 bgm:", b2)
    expect("다음 탭에서 BGM이 실제로 나온다", b2["playing"] is True, b2)
    expect("소리가 난 뒤에는 손짓 감시를 멈춘다", b2["armed"] is False, b2)
    expect("요소 잠금이 풀린 것으로 기록된다 (unlocked)", b2["unlocked"] is True, b2)

    print("[7c] 자동 로그인으로 들어와 막힌 뒤 touchend·click 으로 풀린다")
    load_ready(px, BASE + "/")                        # 이번에도 init script 가 다시 막는다
    px.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
    px.wait_for_timeout(1500)
    c0 = px.evaluate("() => window.__w3d.music.bgm()")
    print("     자동 로그인 직후 bgm:", c0)
    expect("클릭 없이 들어와 막히면 손짓을 기다린다",
           c0["on"] is True and c0["playing"] is False and c0["armed"] is True, c0)
    px.evaluate("() => { window.__failNext = 0; }")
    px.touchscreen.tap(195, 500)
    px.wait_for_timeout(1200)
    c1 = px.evaluate("() => window.__w3d.music.bgm()")
    print("     터치 뒤 bgm:", c1)
    expect("한 번 터치하면 BGM이 나온다", c1["playing"] is True, c1)
    expect("그 뒤로는 다시 기다리지 않는다", c1["armed"] is False, c1)
    preal = [e for e in perr if not any(k in e.lower() for k in
             ("youtube", "ytimg", "compute-pressure", "permissions policy"))]
    expect("7b 화면 오류 0건", len(preal) == 0, preal[:3])
    ctx2.close()

    browser.close()

print()
if FAIL:
    print("실패 %d건:" % len(FAIL))
    for f in FAIL:
        print("  -", f)
    sys.exit(1)
print("음원듣기존 점검 통과")
