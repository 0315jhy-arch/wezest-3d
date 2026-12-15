"""안내원 '부르르' 비교 측정 — 옛 코드와 지금 코드에 같은 잣대를 댄다.

fix16 같은 점검용 손잡이가 없는 옛 index.html 에서도 돌도록, 씬에서 안내원 그룹을
직접 찾아 0.05초 프레임마다 회전·이동을 샘플링한다.
rev  = 프레임 사이 회전 변화의 부호가 뒤집힌 횟수(떨림)
flip = 이동 방향이 뒤집힌 횟수(제자리 왕복)
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5094"
IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 1,
          "is_mobile": True, "has_touch": True}

JS = """(steps) => {
  const b = window.__w3d, groups = {};
  b.scene.traverse(o => {
    if (o.isMesh && o.userData && o.userData.act && o.userData.act.npc) {
      let g = o; while (g.parent && g.parent !== b.scene) g = g.parent;
      groups[o.userData.act.name] = g;
    }});
  const st = {};
  for (const k in groups) st[k] = {prev: groups[k].rotation.y, last: 0, rev: 0,
    fast: 0, lastRev: -9,
    px: groups[k].position.x, pz: groups[k].position.z, hmx: 0, hmz: 0, flip: 0, dist: 0};
  for (let i = 0; i < steps; i++) {
    b.fix9.sim(0.05);
    for (const k in groups) {
      const s = st[k], g = groups[k], r = g.rotation.y;
      let d = r - s.prev;
      while (d > Math.PI) d -= Math.PI * 2;
      while (d < -Math.PI) d += Math.PI * 2;
      if (Math.abs(d) > .05 && Math.sign(d) !== Math.sign(s.last || 0)) {
        s.rev++;
        if (i * .05 - s.lastRev < .35) s.fast++;
        s.lastRev = i * .05;
      }
      if (Math.abs(d) > .05) s.last = d;
      s.prev = r;
      const dx = g.position.x - s.px, dz = g.position.z - s.pz;
      const m = Math.hypot(dx, dz);
      s.dist += m;
      if (m > .004) {
        if ((dx * s.hmx + dz * s.hmz) < -.5 * m * Math.hypot(s.hmx, s.hmz)) s.flip++;
        s.hmx = dx; s.hmz = dz;
      }
      s.px = g.position.x; s.pz = g.position.z;
    }
  }
  return Object.keys(st).map(k => ({name: k, rev: st[k].rev, fast: st[k].fast,
    flip: st[k].flip,
    dist: +st[k].dist.toFixed(1)}));
}"""


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--no-sandbox"])
        try:
            page = b.new_context(**IPHONE).new_page()
            page.on("pageerror", lambda e: print("PAGEERROR", e))
            page.goto(BASE + "/?shot=1&manual=1", wait_until="load", timeout=120000)
            page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                                   timeout=120000)
            page.fill("#nameInput", "정하연")
            page.click("#enterBtn")
            page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
            page.wait_for_timeout(2000)
            for label, steps in (("22s", 440),):
                res = page.evaluate(JS, steps)
                print(label, json.dumps(res, ensure_ascii=False))
        finally:
            b.close()


main()
