"""어워드 점수 계산이 예전과 같은 값인지 확인 (묶은 UNION 질의 검증)."""
import os, sys, tempfile
sys.path.insert(0, ".")
os.environ["WEZEST3D_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "aw.db")
import app
c = app.app.test_client()
for n in ("가", "나"):
    c.post("/api/enter", json={"name": n})
c.post("/api/check", json={"name": "가", "item": "book", "checked": True})
c.post("/api/check", json={"name": "가", "item": "ride", "checked": True})
c.post("/api/check", json={"name": "나", "item": "audio", "checked": True})
c.post("/api/feed", json={"name": "나", "text": "안녕"})
pid = c.get("/api/feed").get_json()["posts"][0]["id"]
c.post("/api/feed/like", json={"name": "가", "id": pid})
c.post("/api/cheer", json={"name": "나", "to": "가"})
d = c.get("/api/awards").get_json()
for s in d["scores"]:
    print({k: s[k] for k in ("name", "core", "reactions", "cheers", "score")})
# 점수 규칙: core*2 + reactions*1 + cheers 표시.  좋아요(reactions)는 글쓴이에게 붙는다.
ok = (any(s["name"] == "가" and s["core"] == 2 and s["cheers"] == 1 and s["score"] == 4
          for s in d["scores"])
      and any(s["name"] == "나" and s["core"] == 1 and s["reactions"] == 1 and s["score"] == 3
              for s in d["scores"]))
print("기대값 일치:", ok)
sys.exit(0 if ok else 1)
