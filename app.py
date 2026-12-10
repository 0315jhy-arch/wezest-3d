"""WEZEST 3D 라운지 서버.

이름 기반 입장(비밀번호 없음). 10코어 도장·코인·상점·피드·사진첩·소원·
전광판·순위·soop 참석/후기·굿모닝카페 인증·AI 제품 상담 API를 제공한다.

DB: DATABASE_URL이 있으면 psycopg(PostgreSQL)를 시도하고, 없거나 연결에
실패하면 SQLite(data/wezest3d.db)로 동작한다. 테스트 격리용으로
WEZEST3D_DB_PATH 환경변수로 SQLite 경로를 바꿀 수 있다.
모든 날짜 계산은 Asia/Seoul 기준이다.
"""

import calendar
import json
import math
import os
import sqlite3
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, request, send_from_directory

BASE = os.path.dirname(os.path.abspath(__file__))
SEOUL = ZoneInfo("Asia/Seoul")

app = Flask(__name__)
# 사진 data URI(약 3MB) + JSON 여유분
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024

# ---------------------------------------------------------------- 10코어
ITEMS = [
    ("ride", "체력단련"),
    ("book", "책 읽기"),
    ("audio", "음원듣기"),
    ("meeting", "미팅 참석"),
    ("product", "제품 애용"),
    ("consumer", "소비자 관리"),
    ("explain", "사업 설명"),
    ("consult", "상담"),
    ("trust", "신뢰 쌓기"),
    ("online", "온라인 소통"),
]
ITEM_IDS = [i for i, _ in ITEMS]
ITEM_LABEL = dict(ITEMS)

PV_GOALS = [
    "opv없애기",
    "신규소비자에게 제품전달하기",
    "뉴핀달성하기",
    "빅제품 이스프링 전달하기",
    "빅제품 엣모스피어스카이 전달하기",
    "빅제품 더마아키텍트 전달하기",
    "빅제품 옵티미스트 전달하기",
    "빅제품 리플렉스1699 전달하기",
]

DEFAULT_CLOTH = 0xA8CBE8
DEFAULT_HAIR = 0x5A4030
MAX_PHOTO_LEN = 3_200_000  # data URI 문자열 길이 상한 (약 3MB)

# ---------------------------------------------------------------- 상점 카탈로그
_CLOTH_COLORS = [
    (0xF2A9B8, "연분홍 옷", 0),
    (0xA8CBE8, "하늘색 옷", 0),
    (0x93B29A, "세이지 옷", 10),
    (0xF6CF9F, "살구색 옷", 10),
    (0xCDBCE6, "라벤더 옷", 15),
    (0xF6E3A1, "버터옐로 옷", 15),
    (0x7FB5AD, "민트 옷", 20),
    (0xF2F0EA, "아이보리 옷", 30),
]
_HAIR_COLORS = [
    (0x3A2C22, "다크브라운 머리", 0),
    (0x5A4030, "브라운 머리", 0),
    (0x7A4A2C, "체스트넛 머리", 10),
    (0xA86A3A, "카라멜 머리", 10),
    (0x222222, "블랙 머리", 15),
    (0x8C8C94, "애쉬그레이 머리", 15),
    (0xD9B98C, "허니블론드 머리", 20),
    (0xB96A7A, "로즈 머리", 30),
]
_ACCESSORIES = [
    ("ribbon", "리본", 30),
    ("cap", "모자", 40),
    ("scarf", "목도리", 35),
    ("glasses", "안경", 45),
    ("diamond_headband", "한정판 다이아몬드 머리띠", 0),
]


def _catalog():
    items = []
    for color, label, price in _CLOTH_COLORS:
        items.append({"id": "cloth_%06x" % color, "kind": "cloth",
                      "label": label, "price": price, "color": color,
                      "buyable": True})
    for color, label, price in _HAIR_COLORS:
        items.append({"id": "hair_%06x" % color, "kind": "hair",
                      "label": label, "price": price, "color": color,
                      "buyable": True})
    for item_id, label, price in _ACCESSORIES:
        items.append({"id": item_id, "kind": "accessory", "label": label,
                      "price": price, "color": None,
                      "buyable": item_id != "diamond_headband"})
    return items


CATALOG = _catalog()
CATALOG_BY_ID = {it["id"]: it for it in CATALOG}

# ---------------------------------------------------------------- 시간
def now_seoul():
    return datetime.now(SEOUL)


def today_str(dt=None):
    return (dt or now_seoul()).strftime("%Y-%m-%d")


def month_str(dt=None):
    return (dt or now_seoul()).strftime("%Y-%m")


def ts_str(dt=None):
    return (dt or now_seoul()).isoformat(timespec="seconds")


# ---------------------------------------------------------------- DB 계층
# SQL은 ? 플레이스홀더로 쓰고 PostgreSQL일 때 %s로 바꾼다.
_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS profiles(
        name TEXT PRIMARY KEY, cloth INTEGER NOT NULL, hair INTEGER NOT NULL,
        coins INTEGER NOT NULL DEFAULT 0, owned TEXT NOT NULL DEFAULT '[]',
        equipped TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS checks(
        name TEXT NOT NULL, day TEXT NOT NULL, item TEXT NOT NULL,
        created_at TEXT NOT NULL, PRIMARY KEY(name, day, item))""",
    """CREATE TABLE IF NOT EXISTS coin_log(
        name TEXT NOT NULL, day TEXT NOT NULL, reason TEXT NOT NULL,
        amount INTEGER NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY(name, day, reason))""",
    """CREATE TABLE IF NOT EXISTS presence(
        name TEXT PRIMARY KEY, x REAL NOT NULL DEFAULT 0,
        z REAL NOT NULL DEFAULT 0, ry REAL NOT NULL DEFAULT 0,
        sitting INTEGER NOT NULL DEFAULT 0, bike INTEGER NOT NULL DEFAULT 0,
        bubble TEXT NOT NULL DEFAULT '', emote TEXT NOT NULL DEFAULT '',
        updated REAL NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS board_events(
        id {ID}, text TEXT NOT NULL, ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS feed_posts(
        id {ID}, name TEXT NOT NULL, text TEXT NOT NULL DEFAULT '',
        photo TEXT, kind TEXT NOT NULL DEFAULT 'feed',
        day TEXT NOT NULL, month TEXT NOT NULL, ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS feed_likes(
        post_id INTEGER NOT NULL, name TEXT NOT NULL,
        PRIMARY KEY(post_id, name))""",
    """CREATE TABLE IF NOT EXISTS album(
        id {ID}, name TEXT NOT NULL, photo TEXT NOT NULL,
        caption TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS wishes(
        id {ID}, name TEXT NOT NULL, text TEXT NOT NULL, ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS soop_attendance(
        name TEXT NOT NULL, day TEXT NOT NULL, mode TEXT NOT NULL,
        ts TEXT NOT NULL, PRIMARY KEY(name, day))""",
    """CREATE TABLE IF NOT EXISTS reviews(
        id {ID}, name TEXT NOT NULL, text TEXT NOT NULL,
        day TEXT NOT NULL, ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS goodmorning(
        name TEXT NOT NULL, day TEXT NOT NULL, ts TEXT NOT NULL,
        PRIMARY KEY(name, day))""",
    """CREATE TABLE IF NOT EXISTS awards(
        month TEXT PRIMARY KEY, name TEXT NOT NULL, ts TEXT NOT NULL)""",
]


class Conn:
    """sqlite3 / psycopg 연결을 같은 인터페이스로 감싼다."""

    def __init__(self, raw, kind):
        self.raw = raw
        self.kind = kind

    def execute(self, sql, params=()):
        if self.kind == "postgres":
            sql = sql.replace("?", "%s")
        cur = self.raw.cursor()
        cur.execute(sql, tuple(params))
        return cur

    def all(self, sql, params=()):
        cur = self.execute(sql, params)
        rows = cur.fetchall()
        cur.close()
        return [dict(r) for r in rows]

    def one(self, sql, params=()):
        rows = self.all(sql, params)
        return rows[0] if rows else None

    def insert_id(self, sql, params=()):
        """id를 돌려주는 INSERT. sql에는 RETURNING을 붙이지 않는다."""
        if self.kind == "postgres":
            cur = self.execute(sql + " RETURNING id", params)
            row = cur.fetchone()
            cur.close()
            return int(dict(row)["id"])
        cur = self.execute(sql, params)
        rid = cur.lastrowid
        cur.close()
        return int(rid)

    _sp_counter = 0

    def try_execute(self, sql, params=()):
        """INSERT 등 실행. 무결성 오류(중복)면 False, 그 외 오류는 전파.
        savepoint를 써서 실패해도 같은 트랜잭션의 앞선 작업은 유지된다."""
        Conn._sp_counter += 1
        sp = "sp_%d" % Conn._sp_counter
        self.execute("SAVEPOINT " + sp)
        try:
            self.execute(sql, params)
        except Exception as exc:
            self.execute("ROLLBACK TO SAVEPOINT " + sp)
            self.execute("RELEASE SAVEPOINT " + sp)
            if _is_integrity_error(exc):
                return False
            raise
        self.execute("RELEASE SAVEPOINT " + sp)
        return True

    def commit(self):
        self.raw.commit()

    def rollback(self):
        try:
            self.raw.rollback()
        except Exception:
            pass

    def close(self):
        try:
            self.raw.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        self.close()
        return False


def _sqlite_path():
    path = os.environ.get("WEZEST3D_DB_PATH") or os.path.join(
        BASE, "data", "wezest3d.db")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    return path


def _connect_sqlite():
    raw = sqlite3.connect(_sqlite_path(), timeout=10)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA journal_mode=WAL")
    return Conn(raw, "sqlite")


def _connect_postgres(url):
    import psycopg
    from psycopg.rows import dict_row
    raw = psycopg.connect(url, connect_timeout=5, row_factory=dict_row)
    return Conn(raw, "postgres")


def _init_schema(conn):
    id_ddl = ("BIGSERIAL PRIMARY KEY" if conn.kind == "postgres"
              else "INTEGER PRIMARY KEY AUTOINCREMENT")
    for ddl in _SCHEMA:
        conn.execute(ddl.replace("{ID}", id_ddl))
    conn.commit()


def _detect_db():
    """DATABASE_URL이 있으면 PostgreSQL을 시도하고 실패하면 SQLite."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        try:
            conn = _connect_postgres(url)
            _init_schema(conn)
            conn.close()
            return "postgres"
        except Exception as exc:  # 연결 실패 시 SQLite로 폴백
            print("[wezest-3d] PostgreSQL 연결 실패, SQLite로 폴백: %s" % exc)
    conn = _connect_sqlite()
    _init_schema(conn)
    conn.close()
    return "sqlite"


DB_KIND = _detect_db()
_DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()


def db():
    if DB_KIND == "postgres":
        return _connect_postgres(_DATABASE_URL)
    return _connect_sqlite()


def _is_integrity_error(exc):
    if isinstance(exc, sqlite3.IntegrityError):
        return True
    return exc.__class__.__name__ in ("UniqueViolation", "IntegrityError")


# ---------------------------------------------------------------- 공통 헬퍼
def err(message, code=400):
    return jsonify({"ok": False, "error": message}), code


def body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def clean_name(value):
    if not isinstance(value, str):
        return None
    name = value.strip()
    if not name or len(name) > 30:
        return None
    return name


def clean_color(value, default):
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    if 0 <= value <= 0xFFFFFF:
        return value
    return default


def clean_text(value, limit):
    if value is None:
        return ""
    if not isinstance(value, str):
        return None
    return value.strip()[:limit]


def validate_photo(value, required=False):
    """(photo_or_None, error_or_None). 빈 값은 None으로 정규화한다."""
    if value is None or value == "":
        if required:
            return None, "사진이 필요해요."
        return None, None
    if not isinstance(value, str):
        return None, "사진 형식이 올바르지 않아요."
    if len(value) > MAX_PHOTO_LEN:
        return None, "사진이 너무 커요. 약 3MB 이하로 올려주세요."
    if not value.startswith("data:image/") or ";base64," not in value[:64]:
        return None, "사진 형식이 올바르지 않아요."
    return value, None


def _loads(value, default):
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
        return parsed if isinstance(parsed, type(default)) else default
    except Exception:
        return default


def profile_dict(row):
    equipped = _loads(row["equipped"], {})
    return {
        "name": row["name"],
        "cloth": int(row["cloth"]),
        "hair": int(row["hair"]),
        "coins": int(row["coins"]),
        "owned": _loads(row["owned"], []),
        "equipped": {
            "cloth": equipped.get("cloth"),
            "hair": equipped.get("hair"),
            "accessory": equipped.get("accessory"),
        },
    }


def ensure_profile(conn, name, cloth=DEFAULT_CLOTH, hair=DEFAULT_HAIR):
    """프로필이 없으면 만든다. (row, created) 반환."""
    row = conn.one("SELECT * FROM profiles WHERE name=?", (name,))
    if row:
        return row, False
    owned = ["cloth_%06x" % cloth, "hair_%06x" % hair]
    equipped = {"cloth": owned[0], "hair": owned[1], "accessory": None}
    now = ts_str()
    conn.try_execute(
        "INSERT INTO profiles(name, cloth, hair, coins, owned, equipped,"
        " created_at, updated_at) VALUES(?,?,?,0,?,?,?,?)",
        (name, cloth, hair, json.dumps(owned), json.dumps(equipped),
         now, now))
    return conn.one("SELECT * FROM profiles WHERE name=?", (name,)), True


def save_wardrobe(conn, name, owned=None, equipped=None):
    row = conn.one("SELECT * FROM profiles WHERE name=?", (name,))
    if owned is None:
        owned = _loads(row["owned"], [])
    if equipped is None:
        equipped = _loads(row["equipped"], {})
    conn.execute(
        "UPDATE profiles SET owned=?, equipped=?, updated_at=? WHERE name=?",
        (json.dumps(owned), json.dumps(equipped), ts_str(), name))
    return owned, equipped


def today_items(conn, name, day=None):
    day = day or today_str()
    rows = conn.all(
        "SELECT item FROM checks WHERE name=? AND day=?", (name, day))
    checked = {r["item"] for r in rows}
    return [i for i in ITEM_IDS if i in checked]


def add_event(conn, text):
    conn.execute("INSERT INTO board_events(text, ts) VALUES(?,?)",
                 (text, ts_str()))


def award_coins(conn, name, day, reason, amount):
    """하루·사유당 1회만 지급. 실제 지급액(0 또는 amount)을 반환."""
    inserted = conn.try_execute(
        "INSERT INTO coin_log(name, day, reason, amount, created_at)"
        " VALUES(?,?,?,?,?)", (name, day, reason, amount, ts_str()))
    if not inserted:
        return 0
    conn.execute("UPDATE profiles SET coins=coins+?, updated_at=?"
                 " WHERE name=?", (amount, ts_str(), name))
    return amount


def revoke_coins(conn, name, day, reason):
    """지급 기록이 있으면 회수한다(잔액 0 미만 금지). 회수액 반환(음수)."""
    row = conn.one(
        "SELECT amount FROM coin_log WHERE name=? AND day=? AND reason=?",
        (name, day, reason))
    if not row:
        return 0
    amount = int(row["amount"])
    conn.execute(
        "DELETE FROM coin_log WHERE name=? AND day=? AND reason=?",
        (name, day, reason))
    conn.execute(
        "UPDATE profiles SET coins=CASE WHEN coins-? >= 0 THEN coins-?"
        " ELSE 0 END, updated_at=? WHERE name=?",
        (amount, amount, ts_str(), name))
    return -amount


def get_coins(conn, name):
    row = conn.one("SELECT coins FROM profiles WHERE name=?", (name,))
    return int(row["coins"]) if row else 0


def apply_check(conn, name, item, checked, day=None):
    """도장 토글 + 코인 규칙. (items, earned) 반환."""
    day = day or today_str()
    existing = conn.one(
        "SELECT item FROM checks WHERE name=? AND day=? AND item=?",
        (name, day, item))
    earned = 0
    if checked and not existing:
        conn.execute(
            "INSERT INTO checks(name, day, item, created_at) VALUES(?,?,?,?)",
            (name, day, item, ts_str()))
        earned = award_coins(conn, name, day, "check:" + item, 1)
        items = today_items(conn, name, day)
        add_event(conn, "%s님이 %s를 완료하였어요 (%d/10)"
                  % (name, ITEM_LABEL[item], len(items)))
        return items, earned
    if not checked and existing:
        conn.execute(
            "DELETE FROM checks WHERE name=? AND day=? AND item=?",
            (name, day, item))
        earned = revoke_coins(conn, name, day, "check:" + item)
    return today_items(conn, name, day), earned


# ---------------------------------------------------------------- 월말 어워드
def _month_winner(conn, month):
    """해당 월 1위. 동점이면 총점에 먼저 도달한 사람, 그래도 같으면 이름순."""
    rows = conn.all(
        "SELECT name, created_at FROM checks WHERE day LIKE ?",
        (month + "-%",))
    totals = {}
    reached = {}
    for r in rows:
        totals[r["name"]] = totals.get(r["name"], 0) + 1
        if r["name"] not in reached or r["created_at"] > reached[r["name"]]:
            reached[r["name"]] = r["created_at"]
    if not totals:
        return None
    best = sorted(totals, key=lambda n: (-totals[n], reached[n], n))[0]
    return best if totals[best] > 0 else None


def _grant_award(conn, month):
    if conn.one("SELECT month FROM awards WHERE month=?", (month,)):
        return
    winner = _month_winner(conn, month)
    if not winner:
        return
    if not conn.try_execute(
            "INSERT INTO awards(month, name, ts) VALUES(?,?,?)",
            (month, winner, ts_str())):
        return
    ensure_profile(conn, winner)
    row = conn.one("SELECT * FROM profiles WHERE name=?", (winner,))
    owned = _loads(row["owned"], [])
    if "diamond_headband" not in owned:
        owned.append("diamond_headband")
    equipped = _loads(row["equipped"], {})
    equipped["accessory"] = "diamond_headband"
    save_wardrobe(conn, winner, owned=owned, equipped=equipped)
    add_event(conn, "%d월 10코어 우수자 %s님이 한정판 다이아몬드 머리띠를"
                    " 받았어요!" % (int(month[5:7]), winner))


def maybe_grant(conn):
    """지난 달, 그리고 이번 달 마지막 날 23:50 이후에는 이번 달 어워드 지급."""
    now = now_seoul()
    prev = (now.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    _grant_award(conn, prev)
    last_day = calendar.monthrange(now.year, now.month)[1]
    if now.day == last_day and (now.hour, now.minute) >= (23, 50):
        _grant_award(conn, month_str(now))


# ---------------------------------------------------------------- 전광판
def build_board(conn):
    maybe_grant(conn)
    now = now_seoul()
    day = today_str(now)
    profiles = conn.all("SELECT name FROM profiles")
    status = []
    for p in profiles:
        items = today_items(conn, p["name"], day)
        status.append({"name": p["name"], "n": len(items),
                       "items": [ITEM_LABEL[i] for i in items]})
    status.sort(key=lambda s: (-s["n"], s["name"]))
    events = [r["text"] for r in conn.all(
        "SELECT text FROM board_events ORDER BY id DESC LIMIT 8")]
    pv_index = (now.year * 12 + (now.month - 1)) % len(PV_GOALS)
    return {
        "today_status": status,
        "events": events,
        "pv_goal": PV_GOALS[pv_index],
        "month_label": "%d월" % now.month,
    }


# ---------------------------------------------------------------- 라우트
@app.route("/")
def index():
    return send_from_directory(BASE, "index.html")


@app.route("/api/health")
def health():
    return jsonify({"ok": True, "app": "wezest-3d", "db": DB_KIND})


@app.route("/api/enter", methods=["POST"])
def api_enter():
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    cloth = clean_color(data.get("cloth"), DEFAULT_CLOTH)
    hair = clean_color(data.get("hair"), DEFAULT_HAIR)
    with db() as conn:
        row, _created = ensure_profile(conn, name, cloth, hair)
        items = today_items(conn, name)
        result = {
            "ok": True,
            "profile": profile_dict(row),
            "today": {"day": today_str(), "items": items, "n": len(items)},
            "board": build_board(conn),
        }
    return jsonify(result)


@app.route("/api/check", methods=["POST"])
def api_check():
    data = body()
    name = clean_name(data.get("name"))
    item = data.get("item")
    if not name:
        return err("이름을 입력해주세요.")
    if item not in ITEM_LABEL:
        return err("알 수 없는 코어 항목이에요.")
    if not isinstance(data.get("checked"), bool):
        return err("checked 값이 필요해요.")
    with db() as conn:
        ensure_profile(conn, name)
        items, earned = apply_check(conn, name, item, data["checked"])
        result = {"ok": True, "items": items, "n": len(items),
                  "coins": get_coins(conn, name), "earned": earned}
    return jsonify(result)


@app.route("/api/presence", methods=["POST"])
def api_presence():
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")

    def num(key):
        value = data.get(key, 0)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if not math.isfinite(value):
            return None
        return float(value)

    x, z, ry = num("x"), num("z"), num("ry")
    if x is None or z is None or ry is None:
        return err("위치 값이 올바르지 않아요.")
    x = max(-200.0, min(200.0, x))
    z = max(-200.0, min(200.0, z))
    bubble = clean_text(data.get("bubble"), 100) or ""
    emote = clean_text(data.get("emote"), 20) or ""
    now_epoch = time.time()
    with db() as conn:
        ensure_profile(conn, name)
        conn.execute(
            "INSERT INTO presence(name, x, z, ry, sitting, bike, bubble,"
            " emote, updated) VALUES(?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(name) DO UPDATE SET x=excluded.x, z=excluded.z,"
            " ry=excluded.ry, sitting=excluded.sitting, bike=excluded.bike,"
            " bubble=excluded.bubble, emote=excluded.emote,"
            " updated=excluded.updated",
            (name, x, z, ry, 1 if data.get("sitting") else 0,
             1 if data.get("bike") else 0, bubble, emote, now_epoch))
        rows = conn.all(
            "SELECT pr.*, p.cloth, p.hair, p.equipped FROM presence pr"
            " JOIN profiles p ON p.name=pr.name"
            " WHERE pr.name<>? AND pr.updated>=?",
            (name, now_epoch - 20))
        others = []
        for r in rows:
            equipped = _loads(r["equipped"], {})
            others.append({
                "name": r["name"], "x": float(r["x"]), "z": float(r["z"]),
                "ry": float(r["ry"]), "sitting": bool(r["sitting"]),
                "bike": bool(r["bike"]), "bubble": r["bubble"],
                "emote": r["emote"], "cloth": int(r["cloth"]),
                "hair": int(r["hair"]),
                "equipped": {
                    "cloth": equipped.get("cloth"),
                    "hair": equipped.get("hair"),
                    "accessory": equipped.get("accessory"),
                },
                "updated": float(r["updated"]),
            })
    return jsonify({"ok": True, "others": others})


@app.route("/api/board")
def api_board():
    with db() as conn:
        board = build_board(conn)
    return jsonify({"ok": True, "board": board})


# ---------------------------------------------------------------- 피드
def _post_dict(conn, row):
    likes = conn.all("SELECT name FROM feed_likes WHERE post_id=? ORDER BY name",
                     (row["id"],))
    liked_by = [r["name"] for r in likes]
    return {"id": int(row["id"]), "name": row["name"], "text": row["text"],
            "photo": row["photo"], "kind": row["kind"], "ts": row["ts"],
            "likes": len(liked_by), "liked_by": liked_by}


@app.route("/api/feed", methods=["GET"])
def api_feed_list():
    with db() as conn:
        rows = conn.all(
            "SELECT * FROM feed_posts WHERE month=? ORDER BY id DESC LIMIT 100",
            (month_str(),))
        posts = [_post_dict(conn, r) for r in rows]
    return jsonify({"ok": True, "posts": posts})


@app.route("/api/feed", methods=["POST"])
def api_feed_create():
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    text = clean_text(data.get("text"), 1000)
    if text is None:
        return err("내용이 올바르지 않아요.")
    photo, photo_err = validate_photo(data.get("photo"))
    if photo_err:
        return err(photo_err)
    kind = data.get("kind") or "feed"
    if kind not in ("feed", "cert"):
        return err("kind는 feed 또는 cert예요.")
    if not text and not photo:
        return err("내용이나 사진을 올려주세요.")
    with db() as conn:
        ensure_profile(conn, name)
        post_id = conn.insert_id(
            "INSERT INTO feed_posts(name, text, photo, kind, day, month, ts)"
            " VALUES(?,?,?,?,?,?,?)",
            (name, text, photo, kind, today_str(), month_str(), ts_str()))
        earned = 0
        if kind == "cert" and len(today_items(conn, name)) == 10:
            earned = award_coins(conn, name, today_str(), "cert10", 10)
        row = conn.one("SELECT * FROM feed_posts WHERE id=?", (post_id,))
        result = {"ok": True, "post": _post_dict(conn, row),
                  "coins": get_coins(conn, name), "earned": earned}
    return jsonify(result)


@app.route("/api/feed/like", methods=["POST"])
def api_feed_like():
    data = body()
    name = clean_name(data.get("name"))
    post_id = data.get("id")
    if not name:
        return err("이름을 입력해주세요.")
    if isinstance(post_id, bool) or not isinstance(post_id, int):
        return err("게시물 id가 필요해요.")
    with db() as conn:
        ensure_profile(conn, name)
        if not conn.one("SELECT id FROM feed_posts WHERE id=?", (post_id,)):
            return err("게시물을 찾을 수 없어요.", 404)
        existing = conn.one(
            "SELECT name FROM feed_likes WHERE post_id=? AND name=?",
            (post_id, name))
        if existing:
            conn.execute(
                "DELETE FROM feed_likes WHERE post_id=? AND name=?",
                (post_id, name))
            liked = False
        else:
            conn.execute(
                "INSERT INTO feed_likes(post_id, name) VALUES(?,?)",
                (post_id, name))
            liked = True
        count = conn.one(
            "SELECT COUNT(*) AS c FROM feed_likes WHERE post_id=?",
            (post_id,))
        result = {"ok": True, "likes": int(count["c"]), "liked": liked}
    return jsonify(result)


# ---------------------------------------------------------------- 사진첩·소원
@app.route("/api/album", methods=["GET"])
def api_album_list():
    with db() as conn:
        rows = conn.all("SELECT * FROM album ORDER BY id DESC LIMIT 100")
        photos = [{"id": int(r["id"]), "name": r["name"],
                   "photo": r["photo"], "caption": r["caption"],
                   "ts": r["ts"]} for r in rows]
    return jsonify({"ok": True, "photos": photos})


@app.route("/api/album", methods=["POST"])
def api_album_create():
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    photo, photo_err = validate_photo(data.get("photo"), required=True)
    if photo_err:
        return err(photo_err)
    caption = clean_text(data.get("caption"), 200)
    if caption is None:
        return err("설명이 올바르지 않아요.")
    with db() as conn:
        ensure_profile(conn, name)
        photo_id = conn.insert_id(
            "INSERT INTO album(name, photo, caption, ts) VALUES(?,?,?,?)",
            (name, photo, caption, ts_str()))
        row = conn.one("SELECT * FROM album WHERE id=?", (photo_id,))
        result = {"ok": True, "photo": {
            "id": int(row["id"]), "name": row["name"], "photo": row["photo"],
            "caption": row["caption"], "ts": row["ts"]}}
    return jsonify(result)


@app.route("/api/wishes", methods=["GET"])
def api_wishes_list():
    with db() as conn:
        rows = conn.all("SELECT * FROM wishes ORDER BY id DESC LIMIT 100")
        wishes = [{"id": int(r["id"]), "name": r["name"], "text": r["text"],
                   "ts": r["ts"]} for r in rows]
    return jsonify({"ok": True, "wishes": wishes})


@app.route("/api/wishes", methods=["POST"])
def api_wishes_create():
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    text = clean_text(data.get("text"), 200)
    if not text:
        return err("소원을 입력해주세요.")
    with db() as conn:
        ensure_profile(conn, name)
        wish_id = conn.insert_id(
            "INSERT INTO wishes(name, text, ts) VALUES(?,?,?)",
            (name, text, ts_str()))
        row = conn.one("SELECT * FROM wishes WHERE id=?", (wish_id,))
        result = {"ok": True, "wish": {
            "id": int(row["id"]), "name": row["name"], "text": row["text"],
            "ts": row["ts"]}}
    return jsonify(result)


# ---------------------------------------------------------------- 순위
@app.route("/api/rankings")
def api_rankings():
    now = now_seoul()
    day, month = today_str(now), month_str(now)
    with db() as conn:
        maybe_grant(conn)
        names = [r["name"] for r in conn.all("SELECT name FROM profiles")]
        today = [{"name": n, "n": len(today_items(conn, n, day))}
                 for n in names]
        today.sort(key=lambda s: (-s["n"], s["name"]))
        month_rows = conn.all(
            "SELECT name, item FROM checks WHERE day LIKE ?", (month + "-%",))
        totals = {n: 0 for n in names}
        per_item = {i: {} for i in ITEM_IDS}
        for r in month_rows:
            totals[r["name"]] = totals.get(r["name"], 0) + 1
            per_item[r["item"]][r["name"]] = \
                per_item[r["item"]].get(r["name"], 0) + 1
        month_list = [{"name": n, "total": t} for n, t in totals.items()]
        month_list.sort(key=lambda s: (-s["total"], s["name"]))
        categories = []
        for item_id, label in ITEMS:
            counts = per_item[item_id]
            if counts:
                best_name = sorted(counts,
                                   key=lambda n: (-counts[n], n))[0]
                categories.append({"item": item_id, "label": label,
                                   "name": best_name,
                                   "count": counts[best_name]})
            else:
                categories.append({"item": item_id, "label": label,
                                   "name": None, "count": 0})
        award_row = conn.one(
            "SELECT month, name FROM awards ORDER BY month DESC LIMIT 1")
        result = {
            "ok": True,
            "today": today,
            "today_best": today[0] if today and today[0]["n"] > 0 else None,
            "month": month_list,
            "month_best": (month_list[0]
                           if month_list and month_list[0]["total"] > 0
                           else None),
            "categories": categories,
            "event": {
                "month_label": "%d월" % now.month,
                "notice": ("%d월 10코어 우수자에게 한정판 다이아몬드 머리띠를"
                           " 드려요!" % now.month),
                "last_award": ({"month": award_row["month"],
                                "name": award_row["name"]}
                               if award_row else None),
            },
        }
    return jsonify(result)


# ---------------------------------------------------------------- 상점
@app.route("/api/shop", methods=["GET"])
def api_shop():
    name = clean_name(request.args.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    with db() as conn:
        row, _created = ensure_profile(conn, name)
        profile = profile_dict(row)
        result = {"ok": True, "coins": profile["coins"],
                  "owned": profile["owned"],
                  "equipped": profile["equipped"], "items": CATALOG}
    return jsonify(result)


@app.route("/api/shop/buy", methods=["POST"])
def api_shop_buy():
    data = body()
    name = clean_name(data.get("name"))
    item_id = data.get("item")
    if not name:
        return err("이름을 입력해주세요.")
    item = CATALOG_BY_ID.get(item_id) if isinstance(item_id, str) else None
    if not item:
        return err("알 수 없는 상품이에요.", 404)
    if not item["buyable"]:
        return err("이 상품은 구매할 수 없어요. 월말 어워드로만 받을 수 있어요.")
    with db() as conn:
        row, _created = ensure_profile(conn, name)
        profile = profile_dict(row)
        if item_id in profile["owned"]:
            return err("이미 보유한 상품이에요.", 409)
        if profile["coins"] < item["price"]:
            return err("코인이 부족해요. (보유 %d, 가격 %d)"
                       % (profile["coins"], item["price"]))
        conn.execute(
            "UPDATE profiles SET coins=coins-?, updated_at=? WHERE name=?",
            (item["price"], ts_str(), name))
        owned = profile["owned"] + [item_id]
        save_wardrobe(conn, name, owned=owned)
        result = {"ok": True, "coins": get_coins(conn, name),
                  "owned": owned}
    return jsonify(result)


@app.route("/api/shop/equip", methods=["POST"])
def api_shop_equip():
    data = body()
    name = clean_name(data.get("name"))
    item_id = data.get("item")
    if not name:
        return err("이름을 입력해주세요.")
    if not isinstance(item_id, str) or not item_id:
        return err("상품을 선택해주세요.")
    with db() as conn:
        row, _created = ensure_profile(conn, name)
        profile = profile_dict(row)
        equipped = dict(profile["equipped"])
        cloth, hair = profile["cloth"], profile["hair"]
        if item_id == "accessory_none":
            equipped["accessory"] = None
        else:
            item = CATALOG_BY_ID.get(item_id)
            if not item:
                return err("알 수 없는 상품이에요.", 404)
            if item_id not in profile["owned"]:
                return err("보유하지 않은 상품이에요. 먼저 구매해주세요.", 403)
            equipped[item["kind"]] = item_id
            if item["kind"] == "cloth":
                cloth = item["color"]
            elif item["kind"] == "hair":
                hair = item["color"]
        conn.execute(
            "UPDATE profiles SET cloth=?, hair=?, updated_at=? WHERE name=?",
            (cloth, hair, ts_str(), name))
        save_wardrobe(conn, name, equipped=equipped)
        result = {"ok": True, "equipped": equipped,
                  "cloth": cloth, "hair": hair}
    return jsonify(result)


# ---------------------------------------------------------------- soop·후기·굿모닝
def _attendance(conn, day):
    rows = conn.all(
        "SELECT name, mode FROM soop_attendance WHERE day=? ORDER BY name",
        (day,))
    return [{"name": r["name"], "mode": r["mode"]} for r in rows]


@app.route("/api/soop", methods=["GET"])
def api_soop_list():
    with db() as conn:
        attendance = _attendance(conn, today_str())
    return jsonify({"ok": True, "attendance": attendance})


@app.route("/api/soop", methods=["POST"])
def api_soop_create():
    data = body()
    name = clean_name(data.get("name"))
    mode = data.get("mode")
    if not name:
        return err("이름을 입력해주세요.")
    if mode not in ("offline", "online"):
        return err("mode는 offline 또는 online이에요.")
    with db() as conn:
        ensure_profile(conn, name)
        conn.execute(
            "INSERT INTO soop_attendance(name, day, mode, ts) VALUES(?,?,?,?)"
            " ON CONFLICT(name, day) DO UPDATE SET mode=excluded.mode,"
            " ts=excluded.ts",
            (name, today_str(), mode, ts_str()))
        result = {"ok": True, "attendance": _attendance(conn, today_str())}
    return jsonify(result)


@app.route("/api/review", methods=["POST"])
def api_review():
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    text = clean_text(data.get("text"), 1000)
    if not text:
        return err("후기를 입력해주세요.")
    with db() as conn:
        ensure_profile(conn, name)
        conn.insert_id(
            "INSERT INTO reviews(name, text, day, ts) VALUES(?,?,?,?)",
            (name, text, today_str(), ts_str()))
        items, earned = apply_check(conn, name, "meeting", True)
        earned += award_coins(conn, name, today_str(), "review", 5)
        result = {"ok": True, "items": items, "n": len(items),
                  "coins": get_coins(conn, name), "earned": earned}
    return jsonify(result)


@app.route("/api/goodmorning", methods=["POST"])
def api_goodmorning():
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    with db() as conn:
        ensure_profile(conn, name)
        already = conn.one(
            "SELECT name FROM goodmorning WHERE name=? AND day=?",
            (name, today_str())) is not None
        if not already:
            conn.execute(
                "INSERT INTO goodmorning(name, day, ts) VALUES(?,?,?)",
                (name, today_str(), ts_str()))
    return jsonify({"ok": True, "already": already})


# ---------------------------------------------------------------- AI 제품 상담
_ASK_RULES = [
    (("이스프링", "정수", "물맛", "수돗물", "미네랄"),
     "이스프링 정수기를 추천해요. 탄소 필터와 UV 램프로 불순물과 미생물을 "
     "줄이면서 미네랄은 남기는 방식이라, 마시는 물맛이 고민일 때 많이 "
     "선택하세요. 필터 교체 주기와 설치 공간을 먼저 확인해보세요."),
    (("엣모스피어", "공기청정", "미세먼지", "알레르기", "공기"),
     "엣모스피어 스카이 공기청정기를 추천해요. 미세먼지와 냄새, 알레르기 "
     "유발 물질을 걸러주는 헤파 필터 방식이라 거실이나 침실 공기가 "
     "걱정될 때 좋아요. 사용 공간 크기에 맞는 모델인지 확인해보세요."),
    (("더마아키텍트", "피부", "주름", "탄력", "미용기기", "리프팅"),
     "더마아키텍트를 추천해요. 집에서 피부 탄력과 결 관리를 돕는 홈케어 "
     "기기예요. 사용 빈도와 함께 쓰는 스킨케어 제품을 같이 점검하면 "
     "좋아요."),
    (("옵티미스트", "눈", "시력", "안구", "눈피로"),
     "옵티미스트를 추천해요. 눈 주변을 따뜻하게 감싸 피로감을 풀어주는 "
     "아이 케어 기기라 화면을 오래 보는 분께 잘 맞아요."),
    (("리플렉서", "리플렉스", "1699", "발마사지", "발바닥", "다리피로"),
     "리플렉서 1699 발마사지기를 추천해요. 발바닥과 종아리를 주물러 "
     "하루 피로를 푸는 데 좋아요. 라운지 리플렉서존에서 10분 체험하면 "
     "제품 애용 코어도 함께 챙길 수 있어요."),
    (("굿모닝", "것모닝", "아침", "단백질", "쉐이크"),
     "굿모닝카페처럼 아침에 단백질 쉐이크로 시작하는 걸 추천해요. "
     "단백질 파우더에 과일이나 채소를 곁들이면 든든한 아침 식사가 돼요."),
    (("더블엑스", "종합비타민", "비타민", "영양제", "피로", "활력"),
     "더블엑스를 추천해요. 비타민·미네랄과 식물영양소를 한 번에 챙기는 "
     "종합 영양 제품이라 식사가 불규칙하거나 활력이 떨어질 때 기본으로 "
     "많이 드세요."),
    (("유산균", "장", "소화", "변비"),
     "유산균 제품을 추천해요. 장 건강이 고민이면 유산균과 함께 식이섬유 "
     "섭취, 물 마시기를 같이 챙기면 좋아요."),
    (("콜라겐", "관절", "뼈", "칼슘"),
     "콜라겐이나 칼슘 제품을 살펴보세요. 관절·뼈 건강은 단백질 섭취와 "
     "꾸준한 체력단련을 함께 하는 게 중요해요."),
    (("다이어트", "체중", "살", "체지방"),
     "체중 관리는 단백질 중심 식사와 체력단련(라이드 30분)을 기본으로, "
     "식사 대용 쉐이크를 활용하는 방법을 추천해요. 무리한 절식은 "
     "피하세요."),
    (("수면", "잠", "불면"),
     "수면이 고민이면 취침 전 카페인 줄이기와 규칙적인 기상 시간이 "
     "기본이에요. 마그네슘이 든 영양 제품을 함께 살펴봐도 좋아요."),
    (("구강", "치약", "칫솔", "입냄새"),
     "구강 케어는 불소 치약과 부드러운 칫솔, 치실 사용이 기본이에요. "
     "글리스터 라인 제품을 살펴보세요."),
    (("세제", "청소", "주방", "세탁"),
     "홈케어 제품으로는 농축 세제를 추천해요. 소량으로 오래 쓰고 "
     "환경 부담도 줄일 수 있어요."),
]


@app.route("/api/ask", methods=["POST"])
def api_ask():
    data = body()
    question = clean_text(data.get("question"), 500)
    if not question:
        return err("질문을 입력해주세요.")
    answer = None
    for keywords, text in _ASK_RULES:
        if any(k in question for k in keywords):
            answer = text
            break
    if answer is None:
        answer = ("어떤 고민인지 조금 더 알려주세요. 물(이스프링), "
                  "공기(엣모스피어 스카이), 피부(더마아키텍트), "
                  "눈(옵티미스트), 발 피로(리플렉서 1699) 같은 빅제품부터 "
                  "굿모닝 단백질, 더블엑스까지 안내해드릴 수 있어요.")
    answer += " (제품 안내는 참고용이며, 건강 고민은 전문가와 상담하세요.)"
    return jsonify({"ok": True, "answer": answer})


# ---------------------------------------------------------------- 오류 처리
@app.errorhandler(404)
def not_found(_e):
    return err("찾을 수 없는 주소예요.", 404)


@app.errorhandler(405)
def method_not_allowed(_e):
    return err("허용되지 않은 요청 방식이에요.", 405)


@app.errorhandler(413)
def too_large(_e):
    return err("파일이 너무 커요. 약 3MB 이하로 올려주세요.", 413)


@app.errorhandler(500)
def server_error(_e):
    return err("서버 오류가 발생했어요. 잠시 후 다시 시도해주세요.", 500)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
