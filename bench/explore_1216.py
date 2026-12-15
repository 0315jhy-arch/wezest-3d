"""2026-12-16 작업용 — 퀸쿡존 오른쪽 바깥(남쪽) 벽 주변에 무엇이 있는지 살펴본다.

카메라를 직접 놓고(프레임 루프를 잠시 멈춤) 캔버스만 찍는다.
사용: python3 bench/explore_1216.py <base_url> <view|all|dump>
결과: bench/results/x16_<view>.png
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

CHROME = "/workspace/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5095"
WANT = (sys.argv[2] if len(sys.argv) > 2 else "all").split(",")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)

IPHONE = {"viewport": {"width": 430, "height": 860}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True,
          "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                         "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                         "Mobile/15E148 Safari/604.1")}

# 이름: (카메라 위치, 바라보는 점)
VIEWS = {
    # 퀸쿡존 정면(광장에서 남쪽 벽을 봄)
    "queen_front": ([-25.5, 1.9, 20.0], [-27.0, 2.6, 32.6]),
    "queen_front_far": ([-25.5, 2.2, 8.0], [-27.0, 2.8, 32.6]),
    # 퀸쿡존 오른쪽 바깥 벽 — 새 A70 액자 자리
    "a70_new": ([-35.0, 2.2, 20.0], [-35.1, 2.9, 32.4]),
    "a70_plaza": ([-24.0, 2.0, 12.0], [-33.0, 3.0, 32.4]),
    "a70_side": ([-30.0, 2.4, 24.0], [-35.1, 2.9, 32.4]),
    # 선반 위 탁상 액자 3개
    "shelf": ([-25.5, 1.7, 14.0], [-25.5, 4.15, 32.2]),
    "shelf_close": ([-25.5, 2.2, 21.0], [-25.5, 4.15, 32.2]),
    # 서쪽 벽 남쪽 모서리
    "west_south": ([-36.0, 2.6, 26.0], [-48.6, 2.6, 28.0]),
}


def canvas_shot(page, name, cam, look):
    page.evaluate("""([c, l]) => {
      const b = window.__w3d;
      b.players.stop();
      b.camera.position.set(c[0], c[1], c[2]);
      b.camera.lookAt(l[0], l[1], l[2]);
      b.renderer.render(b.scene, b.camera);
    }""", [cam, look])
    page.wait_for_timeout(150)
    p = os.path.join(OUT, "x16_%s.png" % name)
    page.locator("#scene canvas").screenshot(path=p, timeout=60000)
    page.evaluate("() => window.__w3d.players.start()")
    print("  saved x16_%s.png" % name)


def dump(page):
    """남쪽 벽(z>30.5) 가까이에 있는 물체들을 이름·월드박스·탭종류와 함께 본다."""
    res = page.evaluate("""() => {
      const b = window.__w3d, out = [];
      b.scene.children.forEach((o, i) => {
        if (!o.visible) return;
        o.updateWorldMatrix(true, true);
        const V = o.position.constructor;
        let lo = null, hi = null, act = null, meshes = 0;
        o.traverse(m => {
          if (!m.isMesh || !m.geometry) return;
          meshes++;
          if (!act && m.userData && m.userData.act) act = m.userData.act.type;
          const g = m.geometry;
          if (!g.boundingBox) g.computeBoundingBox();
          const mn = g.boundingBox.min, mx = g.boundingBox.max;
          for (const c of [[mn.x, mn.y, mn.z], [mx.x, mx.y, mx.z]]) {
            const q = new V(c[0], c[1], c[2]).applyMatrix4(m.matrixWorld);
            if (!lo) {lo = q.clone(); hi = q.clone();}
            else {lo.x = Math.min(lo.x, q.x); lo.y = Math.min(lo.y, q.y); lo.z = Math.min(lo.z, q.z);
                  hi.x = Math.max(hi.x, q.x); hi.y = Math.max(hi.y, q.y); hi.z = Math.max(hi.z, q.z);}
          }
        });
        if (!lo) return;
        const near = hi.z > 30.0 || (lo.x < -32.0 && hi.z > 28.0);
        if (!near) return;
        out.push({i: i, name: o.name || o.type, x: +((lo.x + hi.x) / 2).toFixed(2),
          z: +((lo.z + hi.z) / 2).toFixed(2),
          minx: +lo.x.toFixed(2), maxx: +hi.x.toFixed(2),
          miny: +lo.y.toFixed(2), maxy: +hi.y.toFixed(2),
          minz: +lo.z.toFixed(2), maxz: +hi.z.toFixed(2),
          meshes: meshes, act: act});
      });
      return out;
    }""")
    for r in sorted(res, key=lambda d: d["x"]):
        print(json.dumps(r, ensure_ascii=False))


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--no-sandbox"])
        page = b.new_context(**IPHONE).new_page()
        page.on("pageerror", lambda e: print("PAGEERROR", e))
        page.on("console", lambda m: print("CONSOLE", m.type, m.text[:200])
                if m.type == "error" else None)
        page.goto(BASE + "/?shot=1&manual=1", wait_until="load", timeout=120000)
        page.wait_for_function("() => window.__w3d && window.__w3d.ready === true",
                               timeout=120000)
        page.fill("#nameInput", "정하연")
        page.click("#enterBtn")
        page.wait_for_function("() => window.__w3d.players.me() !== null", timeout=60000)
        page.wait_for_timeout(2400)
        page.evaluate("() => {const n = document.getElementById('pushSheet'); if (n) n.remove();}")
        page.evaluate("() => window.__w3d.players.hideMe(true)")
        dump(page)
        print("a70  ", json.dumps(page.evaluate("() => window.__w3d.fix17.a70()"),
                                ensure_ascii=False))
        print("shelf", json.dumps(page.evaluate("() => window.__w3d.fix17.shelf()"),
                                ensure_ascii=False))
        print("names", page.evaluate("""() => {const n=[];window.__w3d.scene.traverse(o=>{if(o.name)n.push(o.name)});return n.slice(0,60);}"""))
        print("cnt", page.evaluate("""() => {let c=0;window.__w3d.scene.traverse(o=>{if(o.name==="queenA70Frame")c++});return c;}"""))
        for name, (cam, look) in VIEWS.items():
            if WANT[0] != "all" and name not in WANT:
                continue
            canvas_shot(page, name, cam, look)
        b.close()


if __name__ == "__main__":
    main()
