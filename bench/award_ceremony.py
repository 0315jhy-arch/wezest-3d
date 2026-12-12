"""매월 1일 시상식 집계를 지난달(2026-11) 데이터로 검증한다.

실행: sh bench/award_ceremony.sh
"""
import os
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_DB = os.environ.get("WEZEST3D_DB_PATH") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "results", "award_ceremony.db")
if os.path.exists(_DB):
    os.unlink(_DB)
os.environ["WEZEST3D_DB_PATH"] = _DB
import app  # noqa: E402

FAIL = []


def expect(label, cond, extra=""):
    print(("  ✓ " if cond else "  ✗ ") + label + ("" if cond else "  %r" % (extra,)))
    if not cond:
        FAIL.append(label)


def seed(conn, name, days, items):
    for d in days:
        for item in items:
            conn.try_execute(
                "INSERT INTO w3d_checks(name, day, item, created_at) VALUES(?,?,?,?)",
                (name, "2026-11-%02d" % d, item, "2026-11-%02dT09:00:00" % d))


def main():
    with app.db() as conn:
        items10 = [i for i, _ in app.ITEMS if i != "audio"]
        # A: 28일 × 9개 = 252 (텐코어 우수자)
        seed(conn, "열공이", range(1, 29), items10)
        # B: 29일 × 2개 = 58 (꾸준상 — 참여한 날이 가장 많다)
        seed(conn, "꾸준이", range(1, 30), items10[:2])
        # C: 10일 × 3개, 그 10일 모두 음원듣기 포함
        seed(conn, "보통이", range(1, 11), ["ride", "audio", "book"])
        # D: 25일 음원듣기만 (음원듣기상)
        seed(conn, "음악이", range(1, 26), ["audio"])
        # 이번 달(12월) 기록은 시상식에 섞이면 안 된다
        conn.try_execute(
            "INSERT INTO w3d_checks(name, day, item, created_at) VALUES(?,?,?,?)",
            ("음악이", "2026-12-01", "audio", "2026-12-01T09:00:00"))
        conn.commit()

        added = app._finalize_month_awards(conn, "2026-11")
        expect("11월 시상식 결과를 새로 적었다", added)
        rows = {r["kind"]: r for r in conn.all(
            "SELECT kind, name, score, detail FROM w3d_month_awards WHERE month=?",
            ("2026-11",))}
        expect("🏆 텐코어 우수자 = 열공이(252개)",
               rows.get("core") and rows["core"]["name"] == "열공이"
               and rows["core"]["score"] == 252, dict(rows.get("core") or {}))
        expect("🔥 꾸준상 = 꾸준이(29일 참여)",
               rows.get("steady") and rows["steady"]["name"] == "꾸준이"
               and rows["steady"]["score"] == 29, dict(rows.get("steady") or {}))
        expect("🎧 음원듣기상 = 음악이(25일)",
               rows.get("audio") and rows["audio"]["name"] == "음악이"
               and rows["audio"]["score"] == 25, dict(rows.get("audio") or {}))
        expect("지난달 기록만 센다(12월 기록 제외)",
               rows["audio"]["score"] == 25, rows["audio"]["score"])

        again = app._finalize_month_awards(conn, "2026-11")
        expect("두 번 돌려도 결과가 바뀌지 않는다", not again)

        # 12월 1일 아침에 접속한 상황을 만든다
        real_now = app.now_seoul
        app.now_seoul = lambda: datetime(2026, 12, 1, 9, 30, tzinfo=app.SEOUL)
        try:
            app._AWARD_CHECKED_KEY = ""
            board = app.build_board(conn)
        finally:
            app.now_seoul = real_now
        pw = board.get("prev_awards") or {}
        expect("1일이면 시상식이 열린다(is_first_day)", pw.get("is_first_day") is True, pw)
        expect("전광판에 11월 수상자 3명이 실린다",
               [i["name"] for i in pw.get("items", [])] == ["열공이", "꾸준이", "음악이"],
               pw.get("items"))
        expect("전광판의 오늘 날짜는 12월 1일", board.get("day") == "2026-12-01",
               board.get("day"))
        awards = app._month_awards(conn, "2026-11")
        expect("수상 내역에 부문 이름이 있다",
               [a["title"] for a in awards] == ["🏆 텐코어 우수자", "🔥 꾸준상", "🎧 음원듣기상"],
               awards)

        # 1일이 아니면 자동으로 뜨지 않는다
        app.now_seoul = lambda: datetime(2026, 12, 5, 9, 30, tzinfo=app.SEOUL)
        try:
            app._AWARD_CHECKED_KEY = ""
            board5 = app.build_board(conn)
        finally:
            app.now_seoul = real_now
        expect("5일에는 시상식이 자동으로 뜨지 않는다",
               board5["prev_awards"]["is_first_day"] is False, board5["prev_awards"])
        expect("그래도 지난달 수상 내역은 볼 수 있다",
               [i["name"] for i in board5["prev_awards"]["items"]]
               == ["열공이", "꾸준이", "음악이"])

    print()
    if FAIL:
        print("실패 %d건: %s" % (len(FAIL), FAIL))
        sys.exit(1)
    print("모두 통과")


if __name__ == "__main__":
    main()
