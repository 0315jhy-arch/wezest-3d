"""가방 4종(크로스백·백팩·에코백·미니 숄더백)이 캐릭터에 어떻게 보이는지 찍는다.

실행: sh bench/ui_bags.sh
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5067"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)
NAME = "가방" + str(int(time.time()))[-4:]

IPHONE = {
    "viewport": {"width": 390, "height": 844},
    "device_scale_factor": 2,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}


def post(path, payload):
    req = urllib.request.Request(BASE + path, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME, args=[
        "--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--no-sandbox"])
    ctx = browser.new_context(**IPHONE)
    ctx.add_init_script("""
      Object.defineProperty(document,'hidden',{get:()=>false});
      Object.defineProperty(document,'visibilityState',{get:()=>'visible'});
    """)
    page = ctx.new_page()
    page.goto(BASE + "/?manual=1", wait_until="load", timeout=120000)
    page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                          timeout=120000)
    page.fill("#nameInput", NAME)
    page.click("#enterBtn")
    page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
    page.evaluate("""() => {const n=document.getElementById('pushSheet'); if(n) n.remove();}""")
    post("/api/restore", {"name": NAME, "coins": 4000})
    for bag in ("bag_cross", "bag_backpack", "bag_tote", "bag_mini"):
        post("/api/shop/buy", {"name": NAME, "item": bag})
    page.wait_for_timeout(600)
    page.evaluate("() => window.__w3d.zone.shop('bag')")
    page.wait_for_timeout(1200)
    for bag in ("bag_cross", "bag_backpack", "bag_tote", "bag_mini"):
        page.evaluate("""() => {const n=document.getElementById('pushSheet'); if(n) n.remove();}""")
        page.click('[data-preview="%s"]' % bag)
        page.wait_for_timeout(900)
        st = page.evaluate("() => window.__w3d.check.pv()")
        if st.get("bag") != bag:
            page.evaluate("""() => {const n=document.getElementById('pushSheet'); if(n) n.remove();}""")
            page.click('[data-preview="%s"]' % bag)
            page.wait_for_timeout(900)
        for k in range(3):
            el = page.query_selector("#shopPreviewCanvas")
            if el:
                el.screenshot(path=os.path.join(OUT, "bag_%s_%d.png" % (bag, k)))
            page.wait_for_timeout(800)
        print(bag, page.evaluate("() => window.__w3d.check.look()"),
              page.evaluate("() => window.__w3d.check.pv()"))
    page.evaluate("() => window.__w3d.zone.close()")
    page.wait_for_timeout(400)
    page.screenshot(path=os.path.join(OUT, "bag_room.png"))
    browser.close()
