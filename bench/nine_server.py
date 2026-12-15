"""2026-12-15 9건 서버 점검 — 서버 없이(Flask 테스트 클라이언트) 돌린다.

· 새 약속이 올라오면 push_service.notify_message 로 다른 파트너에게 알림을 보내는지
· /static/derma-care-plan.jpg 가 서빙되는지
실행: python3 bench/nine_server.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

DB = os.path.join(tempfile.gettempdir(), "w3d_nine_server.db")
for suffix in ("", "-wal", "-shm"):
    try:
        os.unlink(DB + suffix)
    except OSError:
        pass
os.environ["WEZEST3D_DB_PATH"] = DB

import app as appmod          # noqa: E402
import push_service           # noqa: E402

fails = []


def expect(name, ok, detail=""):
    print(("  OK   " if ok else "  FAIL ") + name + (("  ← " + str(detail)) if detail else ""))
    if not ok:
        fails.append(name)


print("· 새 약속 알림(push_service.notify_message)")
sent = []
orig = push_service.notify_message
push_service.notify_message = lambda *a, **k: sent.append((a, k)) or True
try:
    client = appmod.app.test_client()
    r = client.post("/api/zone_session",
                    json={"name": "점검이", "zone": "derma", "time": "오늘 밤 9시",
                          "title": "더마 같이 케어"})
    body = r.get_json() or {}
    expect("약속 등록이 성공한다", r.status_code == 200 and body.get("ok"), body)
    expect("다른 파트너에게 알림을 보낸다", len(sent) == 1, sent)
    if sent:
        args, kwargs = sent[0]
        expect("알림은 올린 사람 이름으로 나간다", args and args[0] == "점검이", args)
        expect("알림 제목에 만든 사람·약속이 들어간다",
               "약속" in args[1] and "점검이" in args[1], args[1])
        expect("알림 본문에 존·시간·내용이 들어간다",
               "더마" in args[2] and "오늘 밤 9시" in args[2] and "더마 같이 케어" in args[2],
               args[2])
        expect("알림 태그가 약속으로 묶인다", kwargs.get("tag") == "w3d-promise", kwargs)
finally:
    push_service.notify_message = orig

print("· 더마케어 플랜 이미지(/static)")
r = client.get("/static/derma-care-plan.jpg")
expect("이미지가 200 으로 온다", r.status_code == 200, r.status_code)
expect("JPEG 로 온다", (r.headers.get("Content-Type") or "").startswith("image/jpeg"),
       r.headers.get("Content-Type"))
expect("파일이 100KB 이상", len(r.data) > 100000, len(r.data))
r2 = client.get("/static/없는파일.jpg")
expect("없는 파일은 404", r2.status_code == 404, r2.status_code)

print()
if fails:
    print("실패 %d건: %s" % (len(fails), ", ".join(fails)))
    sys.exit(1)
print("전부 통과")
