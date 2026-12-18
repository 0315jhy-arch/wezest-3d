"""WEZEST 3D 라운지 서버.

이름 기반 입장(비밀번호 없음). 10코어 도장·코인·상점·피드·사진첩·소원·
전광판·순위·soop 참석/후기·굿모닝카페 인증·AI 제품 상담 API를 제공한다.

DB: DATABASE_URL이 있으면 psycopg(PostgreSQL)를 시도하고, 없거나 연결에
실패하면 SQLite(data/wezest3d.db)로 동작한다. 테스트 격리용으로
WEZEST3D_DB_PATH 환경변수로 SQLite 경로를 바꿀 수 있다.
모든 날짜 계산은 Asia/Seoul 기준이다.
"""

import calendar
import hashlib
import json
import math
import os
import re
import secrets
import urllib.request
import sqlite3
import threading
import time
import traceback
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, request, send_from_directory

import push_service
import w3d_schema

BASE = os.path.dirname(os.path.abspath(__file__))
SEOUL = ZoneInfo("Asia/Seoul")
# 어느 판이 떠 있는지 /api/health 의 rev 로 확인한다 (배포할 때 같이 올린다).
APP_REV = "2026-12-18.1"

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
    "신규 소비자에게 제품 체험 약속잡기",
    "파트너와 함께 PV 점검하기",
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
_HAIRSTYLES = [
    ("hs_f_long", "기본 롱헤어", 0, "f", "💇‍♀️", "처음부터 가진 기본 머리"),
    ("hs_f_bob", "단발머리", 30, "f", "🪮", "깔끔한 턱선 단발"),
    ("hs_f_short", "숏컷", 35, "f", "✂️", "상큼한 짧은 머리"),
    ("hs_f_pony", "포니테일", 40, "f", "🎀", "높게 묶은 포니테일"),
    ("hs_f_bun", "번머리", 40, "f", "🍡", "동그랗게 올린 번"),
    ("hs_f_wave", "웨이브펌", 50, "f", "🌊", "풍성한 웨이브 펌"),
    ("hs_f_twin", "양갈래", 60, "f", "🎎", "귀여운 양갈래 머리"),
    ("hs_m_basic", "기본 숏", 0, "m", "💇‍♂️", "처음부터 가진 기본 머리"),
    ("hs_m_buzz", "스포츠컷", 25, "m", "⚽", "짧고 시원한 스포츠컷"),
    ("hs_m_part", "가르마", 30, "m", "🪮", "단정한 가르마 머리"),
    ("hs_m_perm", "펌 머리", 50, "m", "🌀", "복슬복슬 펌 머리"),
    ("hs_m_long", "장발", 45, "m", "🎸", "어깨까지 오는 장발"),
    ("hs_m_mohawk", "모히칸", 60, "m", "🔥", "개성 넘치는 모히칸"),
]
_OUTFITS = [
    ("of_f_dress", "기본 원피스", 0, "f", "👗", "처음부터 가진 기본 옷"),
    ("of_f_sport", "운동복", 35, "f", "🏃‍♀️", "라이드 탈 때 딱 좋은 운동복"),
    ("of_f_knit", "니트 스웨터", 40, "f", "🧶", "포근한 터틀넥 니트"),
    ("of_f_hoodie", "후드티", 45, "f", "🧢", "편안한 후드티"),
    ("of_f_jacket", "재킷", 60, "f", "🧥", "세련된 재킷 코디"),
    ("of_f_suit", "정장", 80, "f", "💼", "세미나용 단정한 정장"),
    ("of_f_gown", "드레스", 120, "f", "✨", "반짝이는 파티 드레스"),
    ("of_m_shirt", "기본 셔츠", 0, "m", "👔", "처음부터 가진 기본 옷"),
    ("of_m_sport", "운동복", 35, "m", "🏃‍♂️", "라이드 탈 때 딱 좋은 운동복"),
    ("of_m_knit", "니트 스웨터", 40, "m", "🧶", "포근한 터틀넥 니트"),
    ("of_m_hoodie", "후드티", 45, "m", "🧢", "편안한 후드티"),
    ("of_m_jacket", "재킷", 60, "m", "🧥", "세련된 재킷 코디"),
    ("of_m_suit", "정장", 80, "m", "💼", "세미나용 단정한 정장"),
    ("of_m_tux", "턱시도", 120, "m", "🤵", "멋진 파티 턱시도"),
    # 남녀 공용 브랜드 의상 (가장 비싼 프리미엄, 암웨이 뱃지 부착)
    ("of_all_ride_tee", "25센트라이드 티셔츠", 200, "all", "🚴",
     "검정 티셔츠에 25 CENT RIDE 로고"),
    ("of_all_gut_tee", "것모닝 티셔츠", 200, "all", "☀️",
     "gut morning 로고 티셔츠"),
    ("of_all_queen_apron", "퀸 로고 빨간 앞치마", 200, "all", "👑",
     "빨간 앞치마에 Amway Queen 로고"),
]
BASIC_HAIRSTYLE = {"f": "hs_f_long", "m": "hs_m_basic"}
BASIC_OUTFIT = {"f": "of_f_dress", "m": "of_m_shirt"}
# 소품은 대부분 남녀 공용. 리본만 여자 캐릭터 전용이다.
_ACCESSORIES = [
    ("ribbon", "리본", 30, "f", "🎀", "여자 캐릭터 전용 리본 소품"),
    ("cap", "모자", 40, "all", "🧢", "남녀 공용 모자 소품"),
    ("scarf", "목도리", 35, "all", "🧣", "남녀 공용 목도리 소품"),
    ("glasses", "안경", 45, "all", "👓", "남녀 공용 안경 소품"),
    ("diamond_headband", "한정판 다이아몬드 머리띠", 0, "all", "💎",
     "남녀 공용 · 이달의 10코어 1등 상품"),
]
# 👜 가방 — 몸에 실제로 메고 다니는 소품. 남녀 모두 쓸 수 있는 4종.
_BAGS = [
    ("bag_cross", "크로스백", 45, "👜", "어깨에 비스듬히 메는 크로스백"),
    ("bag_backpack", "백팩", 55, "🎒", "등에 메는 백팩"),
    ("bag_tote", "에코백", 40, "🛍️", "가볍게 손에 드는 에코백"),
    ("bag_mini", "미니 숄더백", 60, "👛", "가볍게 어깨에 거는 미니 숄더백"),
]


def _catalog():
    items = []
    for color, label, price in _CLOTH_COLORS:
        items.append({"id": "cloth_%06x" % color, "kind": "cloth",
                      "label": label, "price": price, "color": color,
                      "gender": "all", "buyable": True})
    for color, label, price in _HAIR_COLORS:
        items.append({"id": "hair_%06x" % color, "kind": "hair",
                      "label": label, "price": price, "color": color,
                      "gender": "all", "buyable": True})
    for item_id, label, price, gender, icon, desc in _HAIRSTYLES:
        items.append({"id": item_id, "kind": "hairstyle", "label": label,
                      "price": price, "color": None, "gender": gender,
                      "icon": icon, "desc": desc, "buyable": price > 0})
    for item_id, label, price, gender, icon, desc in _OUTFITS:
        items.append({"id": item_id, "kind": "outfit", "label": label,
                      "price": price, "color": None, "gender": gender,
                      "icon": icon, "desc": desc, "buyable": price > 0})
    for item_id, label, price, gender, icon, desc in _ACCESSORIES:
        items.append({"id": item_id, "kind": "accessory", "label": label,
                      "price": price, "color": None, "gender": gender,
                      "icon": icon, "desc": desc,
                      "buyable": item_id != "diamond_headband"})
    for item_id, label, price, icon, desc in _BAGS:
        items.append({"id": item_id, "kind": "bag", "label": label,
                      "price": price, "color": None, "gender": "all",
                      "icon": icon, "desc": desc, "buyable": True})
    return items


CATALOG = _catalog()
CATALOG_BY_ID = {it["id"]: it for it in CATALOG}


def gender_ok(item, gender):
    """성별 전용 아이템은 해당 성별만, 공용(all)은 남녀 모두 가능."""
    g = item.get("gender")
    return not g or g == "all" or g == gender

# ---------------------------------------------------------------- 시간
def now_seoul():
    return datetime.now(SEOUL)


def today_str(dt=None):
    return (dt or now_seoul()).strftime("%Y-%m-%d")


def month_str(dt=None):
    return (dt or now_seoul()).strftime("%Y-%m")


def ts_str(dt=None):
    return (dt or now_seoul()).isoformat(timespec="seconds")


# --------------------------------------- ⚡ 짧은 인메모리 읽기 캐시 (존 시트)
# 이 서버에서 Neon 왕복 한 번이 0.3~0.7초라, 존 시트를 열 때마다 DB 를 다녀오면
# 두 번째부터도 1초 가까이 걸린다.  읽기 결과를 짧게(10~30초) 기억해 두고,
# 그 내용을 바꾸는 쓰기 API 가 불릴 때 해당 태그만 즉시 버려서 최신을 보장한다.
#   · 프로세스 안(워커 1개)에서만 쓰는 캐시라 여러 워커 사이 정합 문제가 없다.
#   · 값은 jsonify 로 그대로 나가는 dict/list — 요청 쪽에서 고쳐 쓰지 않는다.
_CACHE = {}
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 600


def cache_get(tag, key):
    ent = _CACHE.get((tag, key))
    if ent is None:
        return None
    if ent[0] < time.time():
        with _CACHE_LOCK:
            _CACHE.pop((tag, key), None)
        return None
    return ent[1]


def cache_put(tag, key, value, ttl):
    with _CACHE_LOCK:
        now = time.time()
        if len(_CACHE) >= _CACHE_MAX:
            for k in [k for k, v in _CACHE.items() if v[0] < now]:
                _CACHE.pop(k, None)
            if len(_CACHE) >= _CACHE_MAX:      # 그래도 많으면 통째로 비운다
                _CACHE.clear()
        _CACHE[(tag, key)] = (now + ttl, value)
    return value


def cache_drop(*tags):
    """그 태그의 캐시를 즉시 버린다 (쓰기 API 가 부른다)."""
    if not tags:
        return
    tags = set(tags)
    with _CACHE_LOCK:
        for k in [k for k in _CACHE if k[0] in tags]:
            _CACHE.pop(k, None)


def memo_read(tag, key, ttl, build):
    """캐시에 있으면 그것을, 없으면 build() 로 만들어 담아 돌려준다."""
    hit = cache_get(tag, key)
    if hit is not None:
        return hit
    return cache_put(tag, key, build(), ttl)


PHOTO_CACHE_LIMIT = 1_500_000   # 사진(data URI) 합계가 이보다 큰 목록은 메모리에 담지 않는다


def memo_photos(tag, key, ttl, build, limit=PHOTO_CACHE_LIMIT):
    """사진이 섞인 목록용 — 사진이 작을 때만 캐시에 담는다(메모리 보호)."""
    hit = cache_get(tag, key)
    if hit is not None:
        return hit
    value = build()
    try:
        size = sum(len(x.get("photo") or "") for x in value
                   if isinstance(x, dict))
        if size <= limit:
            cache_put(tag, key, value, ttl)
    except Exception:
        pass
    return value


# 태그 이름 — 쓰기 API 에서 cache_drop("soop") 처럼 쓴다.
TAG_SOOP = "soop"          # SOOP 참석 표시
TAG_REVIEWS = "reviews"    # SOOP 미팅 후기
TAG_WISHES = "wishes"      # 소원 트리
TAG_ALBUM = "album"        # 사진첩
TAG_ZONES = "zones"        # 존 약속·인증샷
TAG_RANK = "rankings"      # 순위·이벤트
TAG_AWARDS = "awards"      # 명예의 단상
TAG_FEED = "feed"          # 피드
TAG_SHOP = "shop"          # 옷장(코인·보유)
TAG_MEMO = "memo"          # 도장 메모


# ---------------------------------------------------------------- DB 계층
# SQL은 ? 플레이스홀더로 쓰고 PostgreSQL일 때 %s로 바꾼다.
_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS w3d_profiles(
        name TEXT PRIMARY KEY, cloth INTEGER NOT NULL, hair INTEGER NOT NULL,
        gender TEXT NOT NULL DEFAULT 'f',
        coins INTEGER NOT NULL DEFAULT 0, owned TEXT NOT NULL DEFAULT '[]',
        equipped TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS w3d_checks(
        name TEXT NOT NULL, day TEXT NOT NULL, item TEXT NOT NULL,
        created_at TEXT NOT NULL, PRIMARY KEY(name, day, item))""",
    """CREATE TABLE IF NOT EXISTS w3d_coin_log(
        name TEXT NOT NULL, day TEXT NOT NULL, reason TEXT NOT NULL,
        amount INTEGER NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY(name, day, reason))""",
    """CREATE TABLE IF NOT EXISTS w3d_presence(
        name TEXT PRIMARY KEY, x REAL NOT NULL DEFAULT 0,
        z REAL NOT NULL DEFAULT 0, ry REAL NOT NULL DEFAULT 0,
        sitting INTEGER NOT NULL DEFAULT 0, bike INTEGER NOT NULL DEFAULT 0,
        bubble TEXT NOT NULL DEFAULT '', emote TEXT NOT NULL DEFAULT '',
        updated REAL NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS w3d_board_events(
        id {ID}, text TEXT NOT NULL, ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS w3d_feed_posts(
        id {ID}, name TEXT NOT NULL, text TEXT NOT NULL DEFAULT '',
        photo TEXT, kind TEXT NOT NULL DEFAULT 'feed',
        day TEXT NOT NULL, month TEXT NOT NULL, ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS w3d_feed_likes(
        post_id INTEGER NOT NULL, name TEXT NOT NULL,
        PRIMARY KEY(post_id, name))""",
    # 💬 피드 댓글 — 글 하나에 여러 사람이 짧게 달 수 있다.
    """CREATE TABLE IF NOT EXISTS w3d_feed_comments(
        id {ID}, post_id INTEGER NOT NULL, name TEXT NOT NULL,
        text TEXT NOT NULL, ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS w3d_album(
        id {ID}, name TEXT NOT NULL, photo TEXT NOT NULL,
        caption TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS w3d_wishes(
        id {ID}, name TEXT NOT NULL, text TEXT NOT NULL, ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS w3d_soop_attendance(
        name TEXT NOT NULL, day TEXT NOT NULL, mode TEXT NOT NULL,
        ts TEXT NOT NULL, PRIMARY KEY(name, day))""",
    """CREATE TABLE IF NOT EXISTS w3d_reviews(
        id {ID}, name TEXT NOT NULL, text TEXT NOT NULL,
        day TEXT NOT NULL, ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS w3d_goodmorning(
        name TEXT NOT NULL, day TEXT NOT NULL, ts TEXT NOT NULL,
        PRIMARY KEY(name, day))""",
    """CREATE TABLE IF NOT EXISTS w3d_awards(
        month TEXT PRIMARY KEY, name TEXT NOT NULL, ts TEXT NOT NULL)""",
    # 🏆 매월 1일 시상식 — 지난달 기록을 집계해 세 부문 수상자를 적어 둔다.
    #   kind: core(텐코어 우수자) · steady(꾸준상) · audio(음원듣기상)
    """CREATE TABLE IF NOT EXISTS w3d_month_awards(
        month TEXT NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL,
        score INTEGER NOT NULL DEFAULT 0, detail TEXT NOT NULL DEFAULT '',
        ts TEXT NOT NULL, PRIMARY KEY(month, kind))""",
    """CREATE TABLE IF NOT EXISTS w3d_zone_sessions(
        id {ID}, zone TEXT NOT NULL, name TEXT NOT NULL,
        time_text TEXT NOT NULL, title TEXT NOT NULL,
        day TEXT NOT NULL, month TEXT NOT NULL, ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS w3d_zone_joins(
        session_id INTEGER NOT NULL, name TEXT NOT NULL,
        day TEXT NOT NULL, ts TEXT NOT NULL,
        PRIMARY KEY(session_id, name))""",
    """CREATE TABLE IF NOT EXISTS w3d_zone_photos(
        id {ID}, zone TEXT NOT NULL, name TEXT NOT NULL,
        photo TEXT NOT NULL, caption TEXT NOT NULL DEFAULT '',
        day TEXT NOT NULL, month TEXT NOT NULL, ts TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS w3d_wish_prays(
        wish_id INTEGER NOT NULL, name TEXT NOT NULL, ts TEXT NOT NULL,
        PRIMARY KEY(wish_id, name))""",
    """CREATE TABLE IF NOT EXISTS w3d_item_memos(
        name TEXT NOT NULL, day TEXT NOT NULL, item TEXT NOT NULL,
        memo TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL,
        PRIMARY KEY(name, day, item))""",
    """CREATE TABLE IF NOT EXISTS w3d_cheer_msgs(
        id {ID},
        from_name TEXT NOT NULL, to_name TEXT NOT NULL,
        ts REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS w3d_cheers(
        month TEXT NOT NULL, from_name TEXT NOT NULL,
        to_name TEXT NOT NULL, ts TEXT NOT NULL,
        PRIMARY KEY(month, from_name, to_name))""",
]

# 🔔 이 앱만 쓰는 표 — wezest-10core 와 같은 Neon DB(public 스키마)를 쓸 수 있어서
# 앱 표와 똑같이 `w3d_` 접두 이름으로 만든다 (w3d_push_subscriptions 등).
# 10코어의 동명 표와 겹치지 않아 CREATE TABLE IF NOT EXISTS 가 남의 표를
# 지나치거나, 남의 표에 칸을 더하는 일이 없다.
_APP_TABLES = [
    ("push_subscriptions",
     "CREATE TABLE IF NOT EXISTS {t}("
     " name TEXT NOT NULL, endpoint TEXT PRIMARY KEY,"
     " p256dh TEXT NOT NULL DEFAULT '', auth TEXT NOT NULL DEFAULT '',"
     " ua TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,"
     " seen_at TEXT NOT NULL DEFAULT '')",
     "name"),
    ("push_settings",
     "CREATE TABLE IF NOT EXISTS {t}("
     " key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '')",
     None),
    # 📅 정기 알림(아침 8시·밤 10시) 발송 이력 — (날짜, 시간대) 하나에 한 번만.
    ("push_daily_log",
     "CREATE TABLE IF NOT EXISTS {t}("
     " day TEXT NOT NULL, slot TEXT NOT NULL,"
     " sent_at TEXT NOT NULL DEFAULT '',"
     " sent INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0,"
     " PRIMARY KEY(day, slot))",
     None),
    # 🔑 기기 토큰 — 아이디 없이 "한 번 입장하면 계속 그 캐릭터"로 들어오게 하는 열쇠.
    ("device_tokens",
     "CREATE TABLE IF NOT EXISTS {t}("
     " token TEXT PRIMARY KEY, name TEXT NOT NULL,"
     " created_at TEXT NOT NULL, seen_at TEXT NOT NULL DEFAULT '',"
     " ua TEXT NOT NULL DEFAULT '')",
     "name"),
]


class Conn:
    """sqlite3 / psycopg 연결을 같은 인터페이스로 감싼다.

    `pooled` 가 있으면 close() 때 연결을 닫지 않고 풀에 돌려준다 — 요청마다
    Neon 에 새로 접속(TLS 핸드셰이크 + 인증)하느라 1.5~3초씩 걸리던 것을
    이미 열어 둔 연결의 재사용으로 바꾼다.
    """

    def __init__(self, raw, kind, pooled=None):
        self.raw = raw
        self.kind = kind
        self.pooled = pooled
        self._committed = False

    def execute(self, sql, params=()):
        # one_named(autocommit) 뒤에 이어서 쓰는 문장은 새 트랜잭션이라 커밋이
        # 필요하다 — 여기서 그 표시를 지워 두지 않으면 풀에 반납되며 사라진다.
        self._committed = False
        if self.kind == "postgres":
            sql = sql.replace("?", "%s")
        cur = self.raw.cursor()
        cur.execute(sql, tuple(params))
        return cur

    def one_named(self, sql, params):
        """이름 있는 파라미터(%(x)s)로 문장 하나를 실행하고 첫 행을 돌려준다.

        PostgreSQL 에서는 autocommit 으로 보내 문장 자체가 곧 커밋이 되게 하고
        (마지막 COMMIT 왕복을 아낀다), 연결은 곧바로 원래 모드로 되돌린다.
        실패하면 `_committed` 를 되돌려, 뒤이어 예전 방식으로 쓰는 문장이
        제대로 커밋되게 한다 (안 그러면 그 쓰기가 풀에 반납되며 사라진다).
        """
        if self.kind != "postgres":
            raise RuntimeError("one_named 는 PostgreSQL 전용입니다")
        raw = self.raw
        raw.autocommit = True          # 놀고 있는 연결이라 왕복 없이 바뀐다
        try:
            cur = raw.cursor()
            cur.execute(sql, params)
            rows = cur.fetchall()
            cur.close()
        except Exception:
            self._committed = False
            raise
        finally:
            try:
                raw.autocommit = False
            except Exception:
                pass
        self._committed = True         # __exit__ 의 commit() 왕복을 건너뛴다
        return dict(rows[0]) if rows else None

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
        """INSERT 등 실행. 이미 있는 행이면 False, 그 외 오류는 전파.

        예전에는 SAVEPOINT → INSERT → RELEASE 로 세 번 왕복했다.  지금은
        `ON CONFLICT DO NOTHING` 한 문장으로 처리해 (중복이면 0행) 한 번만
        다녀온다 — 이 서버에서는 왕복 하나가 0.7초라 큰 차이다.
        """
        text = sql.rstrip().rstrip(";")
        if "ON CONFLICT" not in text.upper():
            text += " ON CONFLICT DO NOTHING"
        cur = self.execute(text, params)
        try:
            ok = cur.rowcount > 0
        finally:
            cur.close()
        return ok

    def one_named_rollback(self, sql, params):
        """이름 있는 파라미터로 문장을 트랜잭션 안에서 실행하고 **되돌린다**.

        운영 DB 에 흔적을 남기지 않고 점검할 때만 쓴다 (/api/check 의 dry).
        결과 행은 되돌리기 전에 읽은 값이다.
        """
        if self.kind != "postgres":
            raise RuntimeError("one_named_rollback 은 PostgreSQL 전용입니다")
        cur = self.raw.cursor()
        cur.execute(sql, params)
        rows = cur.fetchall()
        cur.close()
        self.raw.rollback()
        return dict(rows[0]) if rows else None

    def commit(self):
        if self._committed:
            self._committed = False
            return
        self.raw.commit()

    def rollback(self):
        try:
            self.raw.rollback()
        except Exception:
            pass

    def close(self):
        if self.pooled is not None:
            try:
                self.pooled.putconn(self.raw)     # 롤백 후 풀에 반납
            except Exception:
                try:
                    self.raw.close()
                except Exception:
                    pass
            self.raw = None
            return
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
    raw.execute("PRAGMA synchronous=FULL")
    raw.execute("PRAGMA busy_timeout=5000")
    return Conn(raw, "sqlite")


def _connect_postgres(url):
    import psycopg
    from psycopg.rows import dict_row
    raw = psycopg.connect(url, connect_timeout=15, row_factory=dict_row,
                        prepare_threshold=None)
    return Conn(raw, "postgres")


_COLUMN_MIGRATIONS = {
    # 이 앱의 표에 필요한 칸이 없으면 채워 넣는다 (예전 표 구조로 만들어진
    # DB 에서도 그대로 쓸 수 있게).  열쇠는 w3d_ 접두까지 붙인 실제 표 이름이다.
    "w3d_profiles": {
        "cloth": "INTEGER NOT NULL DEFAULT 0",
        "hair": "INTEGER NOT NULL DEFAULT 0",
        "gender": "TEXT NOT NULL DEFAULT 'f'",
        "coins": "INTEGER NOT NULL DEFAULT 0",
        "owned": "TEXT NOT NULL DEFAULT '[]'",
        "equipped": "TEXT NOT NULL DEFAULT '{}'",
        "created_at": "TEXT NOT NULL DEFAULT ''",
        "updated_at": "TEXT NOT NULL DEFAULT ''",
    },
    "w3d_presence": {
        "x": "REAL NOT NULL DEFAULT 0", "z": "REAL NOT NULL DEFAULT 0",
        "ry": "REAL NOT NULL DEFAULT 0",
        "sitting": "INTEGER NOT NULL DEFAULT 0",
        "bike": "INTEGER NOT NULL DEFAULT 0",
        "bubble": "TEXT NOT NULL DEFAULT ''",
        "emote": "TEXT NOT NULL DEFAULT ''",
        "updated": "REAL NOT NULL DEFAULT 0",
    },
    "w3d_feed_posts": {
        "photo": "TEXT", "kind": "TEXT NOT NULL DEFAULT 'feed'",
        "day": "TEXT NOT NULL DEFAULT ''",
        "month": "TEXT NOT NULL DEFAULT ''",
        "ts": "TEXT NOT NULL DEFAULT ''",
    },
    "w3d_album": {"caption": "TEXT NOT NULL DEFAULT ''",
                  "ts": "TEXT NOT NULL DEFAULT ''"},
    "w3d_wishes": {"ts": "TEXT NOT NULL DEFAULT ''"},
    "w3d_reviews": {"day": "TEXT NOT NULL DEFAULT ''",
                   "ts": "TEXT NOT NULL DEFAULT ''"},
    "w3d_zone_sessions": {
        "time_text": "TEXT NOT NULL DEFAULT ''",
        "title": "TEXT NOT NULL DEFAULT ''",
        "day": "TEXT NOT NULL DEFAULT ''",
        "month": "TEXT NOT NULL DEFAULT ''",
        "ts": "TEXT NOT NULL DEFAULT ''",
    },
    "w3d_zone_photos": {
        "caption": "TEXT NOT NULL DEFAULT ''",
        "day": "TEXT NOT NULL DEFAULT ''",
        "month": "TEXT NOT NULL DEFAULT ''",
        "ts": "TEXT NOT NULL DEFAULT ''",
    },
    "w3d_item_memos": {"memo": "TEXT NOT NULL DEFAULT ''",
                       "ts": "TEXT NOT NULL DEFAULT ''"},
    "w3d_cheer_msgs": {"ts": "REAL NOT NULL DEFAULT 0"},
}


def _init_schema(conn):
    id_ddl = ("BIGSERIAL PRIMARY KEY" if conn.kind == "postgres"
              else "INTEGER PRIMARY KEY AUTOINCREMENT")
    for ddl in _SCHEMA:
        conn.execute(ddl.replace("{ID}", id_ddl))
    # 🔔 이 앱만 쓰는 표(푸시 구독·설정·기기 토큰)도 앱 표와 같은 w3d_ 접두 이름으로
    #    만든다.  (표 이름이 겹치지 않으므로 public 스키마에 그대로 둘 수 있고,
    #     PgBouncer 풀러에서 search_path 가 유지되지 않는 문제도 없다.)
    #    문장마다 따로 시도해, 하나가 실패해도 DB 판별 자체가 죽지 않게 한다.
    for table, create, index_col in _APP_TABLES:
        try:
            full = w3d_schema.name(conn, table)
            conn.execute(create.format(t=full))
            if index_col:
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_%s_%s ON %s(%s)"
                    % (full, index_col, full, index_col))
            conn.commit()
        except Exception as exc:
            conn.rollback()
            print("[wezest-3d] %s 표를 만들지 못했습니다: %s" % (table, exc), flush=True)
    # 기존 DB 마이그레이션: 없는 칸 채우기
    #   public 스키마의 그 표만 본다. (예전에 모든 스키마를 훑어 다른 앱 스키마의
    #   동명 표를 보고 ALTER 를 건너뛰던 문제를 되풀이하지 않는다.)
    #   PostgreSQL 은 표마다 따로 묻지 않고 모든 표의 칸을 한 번에 받아 온다
    #   (기동할 때 왕복 11번을 아낀다).
    if conn.kind == "postgres":
        marks = ",".join("?" for _ in _COLUMN_MIGRATIONS)
        have = {}
        for r in conn.all(
                "SELECT table_name, column_name FROM information_schema.columns"
                " WHERE table_schema='public' AND table_name IN (" + marks + ")",
                tuple(_COLUMN_MIGRATIONS)):
            have.setdefault(r["table_name"], set()).add(r["column_name"])
    else:
        have = None
    for table, columns in _COLUMN_MIGRATIONS.items():
        if have is not None:
            cols = have.get(table, set())
        else:
            cols = {r["name"] for r in conn.all("PRAGMA table_info(%s)" % table)}
        for col, ddl in columns.items():
            if col not in cols:
                conn.execute("ALTER TABLE %s ADD COLUMN %s %s"
                             % (table, col, ddl))
    conn.commit()


def _normalize_database_url(raw):
    """복사 과정에서 붙은 psql 명령·따옴표 등을 떼고 접속 주소만 남긴다."""
    url = (raw or "").strip()
    match = re.search(r"postgres(?:ql)?://\S+", url)
    if match:
        url = match.group(0)
    url = url.strip().strip("'\"`")
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


_DB_ERROR = ""


def _detect_db():
    """DATABASE_URL이 있으면 PostgreSQL을 시도하고 실패하면 SQLite."""
    global _DB_ERROR
    url = _normalize_database_url(os.environ.get("DATABASE_URL", ""))
    if not url:
        _DB_ERROR = "DATABASE_URL 없음"
    else:
        try:
            conn = _connect_postgres(url)
            _init_schema(conn)
            conn.close()
            return "postgres"
        except Exception as exc:  # 연결 실패 시 SQLite로 폴백
            msg = re.sub(r"postgres(?:ql)?://\S+", "[주소 가림]", str(exc))
            msg = re.sub(r"password[^\s]*", "password=[가림]", msg, flags=re.I)
            _DB_ERROR = "%s: %s" % (exc.__class__.__name__, msg[:200])
            print("[wezest-3d] PostgreSQL 연결 실패, SQLite로 폴백: %s" % _DB_ERROR)
    conn = _connect_sqlite()
    _init_schema(conn)
    conn.close()
    return "sqlite"


DB_KIND = _detect_db()
_DATABASE_URL = _normalize_database_url(os.environ.get("DATABASE_URL", ""))


def db():
    if DB_KIND == "postgres":
        return _connect_pooled(_DATABASE_URL)
    return _connect_sqlite()


# --------------------------------------------------- PostgreSQL 연결 풀
# 예전에는 요청마다 psycopg.connect() 로 Neon 에 새로 접속했다.  TLS·인증·
# PgBouncer 핸드셰이크가 매번 붙어 /api/board 한 번에 2.7초, /api/feed 1.6초가
# 걸렸다(하트비트는 2.5초마다!).  연결을 몇 개 열어 두고 돌려쓰면 그 비용은
# 앱을 켤 때 한 번만 든다.
#   · max_size 8 — gunicorn gthread 스레드 수와 맞춘다(워커 1개).
#   · check_connection — 놀고 있던 연결이 서버에서 끊겼는지 보고, 끊겼으면 새로 연다
#     (Neon 은 한동안 조용하면 컴퓨트를 재우며 연결을 정리한다).
#   · prepare_threshold=None — PgBouncer(트랜잭션 풀링)에서 prepared statement 금지.
_POOL = None
_POOL_ERROR = ""


def _postgres_pool(url):
    """지연 생성.  psycopg_pool 이 없으면 None (그때는 예전처럼 매번 접속)."""
    global _POOL, _POOL_ERROR
    if _POOL is not None or _POOL_ERROR:
        return _POOL
    try:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
    except Exception as exc:               # 패키지가 아직 없을 때
        _POOL_ERROR = "%s: %s" % (exc.__class__.__name__, exc)
        print("[wezest-3d] 연결 풀을 쓰지 못해 매번 접속합니다: %s" % _POOL_ERROR,
              flush=True)
        return None
    try:
        _POOL = ConnectionPool(
            conninfo=url,
            min_size=1,
            max_size=8,
            timeout=12,                    # 연결을 못 얻으면 12초 안에 포기
            max_idle=240,
            max_lifetime=1800,
            check=ConnectionPool.check_connection,
            kwargs={"connect_timeout": 10, "row_factory": dict_row,
                    "prepare_threshold": None},
            name="w3d",
        )
        _POOL.wait(timeout=12)             # 첫 연결이 열릴 때까지 (앱 기동 시 1회)
    except Exception as exc:
        _POOL_ERROR = "%s: %s" % (exc.__class__.__name__, exc)
        print("[wezest-3d] 연결 풀 기동 실패, 매번 접속으로 돌아갑니다: %s" % _POOL_ERROR,
              flush=True)
        _POOL = None
    return _POOL


def _connect_pooled(url):
    pool = _postgres_pool(url)
    if pool is None:
        return _connect_postgres(url)
    try:
        raw = pool.getconn()
    except Exception as exc:
        # 풀에서 연결을 못 얻으면(기동 실패·전부 놀고 있음) 이 요청만 예전
        # 방식으로 처리하고, 풀은 더 이상 쓰지 않는다 (앱이 멈추지 않게).
        global _POOL, _POOL_ERROR
        _POOL_ERROR = "getconn %s: %s" % (exc.__class__.__name__, str(exc)[:120])
        _POOL = None
        print("[wezest-3d] 연결 풀 사용 중지: %s" % _POOL_ERROR, flush=True)
        return _connect_postgres(url)
    return Conn(raw, "postgres", pooled=pool)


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
    name = " ".join(value.split())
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
        "gender": (row["gender"] if "gender" in row.keys() else "f") or "f",
        "coins": int(row["coins"]),
        "owned": _loads(row["owned"], []),
        "equipped": {
            "cloth": equipped.get("cloth"),
            "hair": equipped.get("hair"),
            "accessory": equipped.get("accessory"),
            "hairstyle": equipped.get("hairstyle"),
            "outfit": equipped.get("outfit"),
            "bag": equipped.get("bag"),
        },
    }


def ensure_profile(conn, name, cloth=DEFAULT_CLOTH, hair=DEFAULT_HAIR, gender=None):
    """프로필이 없으면 만든다. (row, created) 반환."""
    row = conn.one("SELECT * FROM w3d_profiles WHERE name=?", (name,))
    if row:
        if gender in ("f", "m"):
            conn.execute("UPDATE w3d_profiles SET gender=?, updated_at=?"
                         " WHERE name=?", (gender, ts_str(), name))
            row = conn.one("SELECT * FROM w3d_profiles WHERE name=?", (name,))
        # 기존 사용자: 기본 헤어/옷 보장 + 성별이 바뀌면 기본으로 되돌림
        g = row["gender"] if row["gender"] in ("f", "m") else "f"
        owned = _loads(row["owned"], [])
        equipped = _loads(row["equipped"], {})
        changed = False
        for basic in (BASIC_HAIRSTYLE[g], BASIC_OUTFIT[g]):
            if basic not in owned:
                owned.append(basic)
                changed = True
        for kind, basics in (("hairstyle", BASIC_HAIRSTYLE),
                             ("outfit", BASIC_OUTFIT)):
            cur = CATALOG_BY_ID.get(equipped.get(kind) or "")
            if not cur or not gender_ok(cur, g) or equipped.get(kind) not in owned:
                equipped[kind] = basics[g]
                changed = True
        # 소품·가방은 성별이 바뀌었거나 보유 목록에서 빠졌으면 벗긴다
        # (여자 전용이 된 리본을 남자 캐릭터가 계속 쓰고 있던 경우 등).
        for kind in ("accessory", "bag"):
            cur = CATALOG_BY_ID.get(equipped.get(kind) or "")
            if cur and (not gender_ok(cur, g) or equipped.get(kind) not in owned):
                equipped[kind] = None
                changed = True
        if changed:
            conn.execute(
                "UPDATE w3d_profiles SET owned=?, equipped=?, updated_at=?"
                " WHERE name=?",
                (json.dumps(owned), json.dumps(equipped), ts_str(), name))
            row = conn.one("SELECT * FROM w3d_profiles WHERE name=?", (name,))
        return row, False
    g = gender if gender in ("f", "m") else "f"
    owned = ["cloth_%06x" % cloth, "hair_%06x" % hair,
             BASIC_HAIRSTYLE[g], BASIC_OUTFIT[g]]
    equipped = {"cloth": owned[0], "hair": owned[1], "accessory": None,
                "hairstyle": BASIC_HAIRSTYLE[g], "outfit": BASIC_OUTFIT[g],
                "bag": None}
    now = ts_str()
    conn.try_execute(
        "INSERT INTO w3d_profiles(name, cloth, hair, gender, coins, owned,"
        " equipped, created_at, updated_at) VALUES(?,?,?,?,0,?,?,?,?)",
        (name, cloth, hair, gender if gender in ("f", "m") else "f",
         json.dumps(owned), json.dumps(equipped), now, now))
    return conn.one("SELECT * FROM w3d_profiles WHERE name=?", (name,)), True


def save_wardrobe(conn, name, owned=None, equipped=None):
    row = conn.one("SELECT * FROM w3d_profiles WHERE name=?", (name,))
    if owned is None:
        owned = _loads(row["owned"], [])
    if equipped is None:
        equipped = _loads(row["equipped"], {})
    conn.execute(
        "UPDATE w3d_profiles SET owned=?, equipped=?, updated_at=? WHERE name=?",
        (json.dumps(owned), json.dumps(equipped), ts_str(), name))
    return owned, equipped


def today_items(conn, name, day=None):
    day = day or today_str()
    rows = conn.all(
        "SELECT item FROM w3d_checks WHERE name=? AND day=?", (name, day))
    checked = {r["item"] for r in rows}
    return [i for i in ITEM_IDS if i in checked]


def today_items_map(conn, day):
    """그날 전체 도장을 한 번에 읽어 {이름: [항목…]} 로.  (프로필 수만큼
    같은 질의를 되풀이하던 N+1 을 없앨 때 쓴다.)"""
    out = {}
    for r in conn.all("SELECT name, item FROM w3d_checks WHERE day=?", (day,)):
        out.setdefault(r["name"], set()).add(r["item"])
    return {n: [i for i in ITEM_IDS if i in got] for n, got in out.items()}


def add_event(conn, text):
    conn.execute("INSERT INTO w3d_board_events(text, ts) VALUES(?,?)",
                 (text, ts_str()))
    _board_changed()            # 전광판 내용이 바뀌었으니 캐시를 버린다


def award_coins(conn, name, day, reason, amount):
    """하루·사유당 1회만 지급. 실제 지급액(0 또는 amount)을 반환."""
    inserted = conn.try_execute(
        "INSERT INTO w3d_coin_log(name, day, reason, amount, created_at)"
        " VALUES(?,?,?,?,?)", (name, day, reason, amount, ts_str()))
    if not inserted:
        return 0
    conn.execute("UPDATE w3d_profiles SET coins=coins+?, updated_at=?"
                 " WHERE name=?", (amount, ts_str(), name))
    cache_drop(TAG_SHOP)        # 코인이 바뀌었으니 옷장 머리말도 새로 읽는다
    return amount


def revoke_coins(conn, name, day, reason):
    """지급 기록이 있으면 회수한다(잔액 0 미만 금지). 회수액 반환(음수)."""
    row = conn.one(
        "SELECT amount FROM w3d_coin_log WHERE name=? AND day=? AND reason=?",
        (name, day, reason))
    if not row:
        return 0
    amount = int(row["amount"])
    conn.execute(
        "DELETE FROM w3d_coin_log WHERE name=? AND day=? AND reason=?",
        (name, day, reason))
    conn.execute(
        "UPDATE w3d_profiles SET coins=CASE WHEN coins-? >= 0 THEN coins-?"
        " ELSE 0 END, updated_at=? WHERE name=?",
        (amount, amount, ts_str(), name))
    cache_drop(TAG_SHOP)
    return -amount


def get_coins(conn, name):
    row = conn.one("SELECT coins FROM w3d_profiles WHERE name=?", (name,))
    return int(row["coins"]) if row else 0


def apply_check(conn, name, item, checked, day=None):
    """도장 토글 + 코인 규칙. (items, earned) 반환."""
    day = day or today_str()
    _board_changed()
    have = {r["item"] for r in conn.all(
        "SELECT item FROM w3d_checks WHERE name=? AND day=?", (name, day))}
    earned = 0
    if checked and item not in have:
        conn.execute(
            "INSERT INTO w3d_checks(name, day, item, created_at) VALUES(?,?,?,?)"
            " ON CONFLICT DO NOTHING", (name, day, item, ts_str()))
        have.add(item)
        earned = award_coins(conn, name, day, "check:" + item, 1)
        items = [i for i in ITEM_IDS if i in have]
        add_event(conn, "%s님이 %s를 완료하였어요 (%d/10)"
                  % (name, ITEM_LABEL[item], len(items)))
        return items, earned
    if not checked and item in have:
        conn.execute("DELETE FROM w3d_checks WHERE name=? AND day=? AND item=?",
                     (name, day, item))
        have.discard(item)
        earned = revoke_coins(conn, name, day, "check:" + item)
    return [i for i in ITEM_IDS if i in have], earned


# ---------------------------------------- ⚡ 도장 한 번 = DB 왕복 한 번 (PostgreSQL)
# 예전 /api/check 는 프로필 확인 → 오늘 도장 조회 → 도장 추가/삭제 → 코인 기록 →
# 코인 잔액 → 전광판 알림 → 코인 재조회 로 **7~9번** Neon 을 다녀왔다.  이 환경의
# 왕복 한 번이 0.3~0.7초라 도장 하나에 2~3초가 걸렸다.
#   · 지금은 위 단계를 한 문장(CTE)으로 묶어 **왕복 1번**으로 끝낸다. autocommit 으로
#     보내므로 마지막 COMMIT 왕복도 없다.
#   · 문장 하나가 실패하면(예: 예상 못 한 DB 차이) 그 요청만 예전 방식으로 처리하고
#     이 프로세스에서는 빠른 길을 꺼 둔다 — 도장이 유실되거나 두 번 계산되지 않는다.
#     (autocommit 한 문장은 전부 되거나 전부 안 되므로 반쯤 적용되는 일이 없다.)
_CHECK_ONCE_SQL = """
WITH ins AS (
    INSERT INTO w3d_checks(name, day, item, created_at)
    SELECT %(name)s, %(day)s, %(item)s, %(ts)s
     WHERE %(on)s::boolean
       AND EXISTS (SELECT 1 FROM w3d_profiles WHERE name=%(name)s)
       AND NOT EXISTS (SELECT 1 FROM w3d_checks
                        WHERE name=%(name)s AND day=%(day)s AND item=%(item)s)
    ON CONFLICT DO NOTHING
    RETURNING item
), gone AS (
    DELETE FROM w3d_checks
     WHERE NOT %(on)s::boolean
       AND name=%(name)s AND day=%(day)s AND item=%(item)s
    RETURNING item
), give AS (
    INSERT INTO w3d_coin_log(name, day, reason, amount, created_at)
    SELECT %(name)s, %(day)s, %(reason)s, 1, %(ts)s
     WHERE EXISTS (SELECT 1 FROM ins)
    ON CONFLICT DO NOTHING
    RETURNING amount
), take AS (
    DELETE FROM w3d_coin_log
     WHERE name=%(name)s AND day=%(day)s AND reason=%(reason)s
       AND EXISTS (SELECT 1 FROM gone)
    RETURNING amount
), bal AS (
    UPDATE w3d_profiles
       SET coins = GREATEST(0, coins
                   + COALESCE((SELECT SUM(amount) FROM give), 0)
                   - COALESCE((SELECT SUM(amount) FROM take), 0)),
           updated_at = %(ts)s
     WHERE name=%(name)s
       AND COALESCE((SELECT SUM(amount) FROM give), 0)
         + COALESCE((SELECT SUM(amount) FROM take), 0) <> 0
    RETURNING coins
), evt AS (
    INSERT INTO w3d_board_events(text, ts)
    SELECT concat(%(name)s::text, '님이 ', %(label)s::text, '를 완료하였어요 (',
                  (SELECT COUNT(*) FROM w3d_checks
                    WHERE name=%(name)s AND day=%(day)s)
                  + (CASE WHEN EXISTS (SELECT 1 FROM ins) THEN 1 ELSE 0 END),
                  '/10)'), %(ts)s
     WHERE EXISTS (SELECT 1 FROM ins)
), leftov AS (
    SELECT item FROM w3d_checks WHERE name=%(name)s AND day=%(day)s
    EXCEPT SELECT item FROM gone
    UNION SELECT item FROM ins
)
SELECT COALESCE((SELECT coins FROM bal),
                (SELECT coins FROM w3d_profiles WHERE name=%(name)s)) AS coins,
       COALESCE((SELECT string_agg(item, ',') FROM leftov), '') AS items,
       (CASE WHEN EXISTS (SELECT 1 FROM ins) THEN 1 ELSE 0 END) AS added,
       (CASE WHEN EXISTS (SELECT 1 FROM gone) THEN 1 ELSE 0 END) AS removed,
       COALESCE((SELECT 1 FROM give LIMIT 1), 0)
         - COALESCE((SELECT 1 FROM take LIMIT 1), 0) AS earned
"""

_FAST_CHECK = True          # 빠른 길을 쓸 수 있는가 (한 번 실패하면 이 프로세스에서 끔)


def check_once(conn, name, item, checked, dry=False):
    """도장 토글을 한 문장으로.  (items, coins, earned, added) 반환.

    dry=True 면 같은 문장을 실행해 결과만 보고 되돌린다(운영 점검용, 흔적 없음).
    프로필이 없으면 None 을 돌려 호출한 쪽이 예전 방식(ensure_profile)으로 넘어간다.
    """
    day = today_str()
    params = {"name": name, "day": day, "item": item, "on": bool(checked),
              "reason": "check:" + item, "label": ITEM_LABEL[item], "ts": ts_str()}
    if dry:
        row = conn.one_named_rollback(_CHECK_ONCE_SQL, params)
    else:
        row = conn.one_named(_CHECK_ONCE_SQL, params)
    if not row or row.get("coins") is None:
        return None
    got = set((row.get("items") or "").split(",")) - {""}
    items = [i for i in ITEM_IDS if i in got]
    return (items, int(row["coins"]), int(row.get("earned") or 0),
            bool(row.get("added")), bool(row.get("removed")))


# ---------------------------------------------------------------- 월말 어워드
def _month_winner(conn, month):
    """해당 월 1위. 동점이면 총점에 먼저 도달한 사람, 그래도 같으면 이름순."""
    rows = conn.all(
        "SELECT name, created_at FROM w3d_checks WHERE day LIKE ?",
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
    if conn.one("SELECT month FROM w3d_awards WHERE month=?", (month,)):
        return
    winner = _month_winner(conn, month)
    if not winner:
        return
    if not conn.try_execute(
            "INSERT INTO w3d_awards(month, name, ts) VALUES(?,?,?)",
            (month, winner, ts_str())):
        return
    ensure_profile(conn, winner)
    row = conn.one("SELECT * FROM w3d_profiles WHERE name=?", (winner,))
    owned = _loads(row["owned"], [])
    if "diamond_headband" not in owned:
        owned.append("diamond_headband")
    equipped = _loads(row["equipped"], {})
    equipped["accessory"] = "diamond_headband"
    save_wardrobe(conn, winner, owned=owned, equipped=equipped)
    add_event(conn, "%d월 10코어 우수자 %s님이 한정판 다이아몬드 머리띠를"
                    " 받았어요!" % (int(month[5:7]), winner))


def maybe_grant(conn):
    """지난 달, 그리고 이번 달 마지막 날 23:50 이후에는 이번 달 어워드 지급.

    같은 날(23시 이후면 그 시간대까지) 한 번 확인했으면 다시 묻지 않는다 —
    전광판을 만들 때마다 어워드 표와 지난달 기록을 조회하던 것을 줄인다.
    """
    global _AWARD_CHECKED_KEY
    now = now_seoul()
    key = today_str(now) + ("|end" if now.hour >= 23 else "")
    if _AWARD_CHECKED_KEY == key:
        return
    _AWARD_CHECKED_KEY = key
    prev = (now.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    _grant_award(conn, prev)
    _finalize_month_awards(conn, prev)
    last_day = calendar.monthrange(now.year, now.month)[1]
    if now.day == last_day and (now.hour, now.minute) >= (23, 50):
        _grant_award(conn, month_str(now))


_AWARD_CHECKED_KEY = ""


# ------------------------------------------- 🏆 매월 1일 시상식 (지난달 집계)
# 매월 1일(KST)에 지난달 기록으로 세 부문 수상자를 정해 표에 적어 두고,
# 화면은 그 표를 읽어 시상식 모달·명예의 단상에 보여 준다.
MONTH_AWARD_KINDS = (
    ("core", "🏆 텐코어 우수자", "개"),
    ("steady", "🔥 꾸준상", "일 참여"),
    ("audio", "🎧 음원듣기상", "일"),
)


def _month_award_rows(conn, month):
    """한 달 기록으로 세 부문 수상자 후보를 고른다.

    · 텐코어 우수자 — 그 달 도장을 가장 많이 찍은 사람(동점이면 총점에 먼저 도달한 사람)
    · 꾸준상 — 가장 많은 날(서로 다른 날짜) 참여한 사람(동점이면 도장 수, 그다음 이름)
    · 음원듣기상 — '음원듣기'를 가장 많은 날 완료한 사람(동점이면 먼저 들은 사람)
    """
    rows = conn.all(
        "SELECT name, day, item, created_at FROM w3d_checks WHERE day LIKE ?",
        (month + "-%",))
    if not rows:
        return []
    totals, days, audio_days = {}, {}, {}
    last_ts, audio_ts = {}, {}
    for r in rows:
        n = r["name"]
        totals[n] = totals.get(n, 0) + 1
        days.setdefault(n, set()).add(r["day"])
        if n not in last_ts or r["created_at"] > last_ts[n]:
            last_ts[n] = r["created_at"]
        if r["item"] == "audio":
            audio_days.setdefault(n, set()).add(r["day"])
            if n not in audio_ts or r["created_at"] < audio_ts[n]:
                audio_ts[n] = r["created_at"]
    out = []
    if totals:
        best = sorted(totals, key=lambda n: (-totals[n], last_ts.get(n, ""), n))[0]
        out.append(("core", best, totals[best], "한 달 %d개" % totals[best]))
    if days:
        best = sorted(days, key=lambda n: (-len(days[n]), -totals.get(n, 0), n))[0]
        out.append(("steady", best, len(days[best]), "%d일 참여" % len(days[best])))
    if audio_days:
        best = sorted(audio_days,
                      key=lambda n: (-len(audio_days[n]), audio_ts.get(n, ""), n))[0]
        out.append(("audio", best, len(audio_days[best]),
                    "%d일 완료" % len(audio_days[best])))
    return out


def _finalize_month_awards(conn, month):
    """지난달 시상식 결과를 표에 적어 둔다. 이미 적어 둔 부문은 건드리지 않는다."""
    have = {r["kind"] for r in conn.all(
        "SELECT kind FROM w3d_month_awards WHERE month=?", (month,))}
    if len(have) >= len(MONTH_AWARD_KINDS):
        return False
    added = False
    for kind, name, score, detail in _month_award_rows(conn, month):
        if kind in have:
            continue
        if conn.try_execute(
                "INSERT INTO w3d_month_awards(month, kind, name, score, detail, ts)"
                " VALUES(?,?,?,?,?,?)", (month, kind, name, int(score), detail, ts_str())):
            added = True
    if added:
        got = {r["kind"]: r["name"] for r in conn.all(
            "SELECT kind, name FROM w3d_month_awards WHERE month=?", (month,))}
        parts = ["%s %s님" % (title, got[kind])
                 for kind, title, _unit in MONTH_AWARD_KINDS if got.get(kind)]
        if parts:
            add_event(conn, "🎉 %d월 시상식 · %s" % (int(month[5:7]), " · ".join(parts)))
    return added


def _month_awards(conn, month):
    """표에 적힌 지난달 수상 내역 (시상식 모달·명예의 단상이 같이 쓴다)."""
    rows = {r["kind"]: r for r in conn.all(
        "SELECT kind, name, score, detail FROM w3d_month_awards WHERE month=?",
        (month,))}
    out = []
    for kind, title, unit in MONTH_AWARD_KINDS:
        row = rows.get(kind)
        out.append({"kind": kind, "title": title, "unit": unit,
                    "name": row["name"] if row else "",
                    "score": int(row["score"]) if row else 0,
                    "detail": row["detail"] if row else ""})
    return out


# ---------------------------------------------------------------- 전광판
def build_board(conn):
    """전광판 데이터.  4초 안에 여러 기기가 불러도 DB 는 한 번만 조회한다.

    (도장·이벤트·어워드가 바뀌면 _board_changed() 로 캐시를 지운다.)
    """
    global _BOARD_CACHE
    key = today_str()
    cached = _BOARD_CACHE
    if cached and cached[0] == key and time.time() - cached[1] < _BOARD_TTL:
        return cached[2]
    value = _build_board(conn)
    _BOARD_CACHE = (key, time.time(), value)
    return value


def board_cached():
    """지금 그대로 쓸 수 있는 전광판이 있으면 DB 접속 없이 바로 돌려준다."""
    c = _BOARD_CACHE
    if c and c[0] == today_str() and time.time() - c[1] < _BOARD_TTL:
        return c[2]
    return None


def _board_changed():
    global _BOARD_CACHE
    _BOARD_CACHE = None


_BOARD_TTL = 20.0   # 화면이 15초마다 물어본다 — 그 사이엔 캐시로 바로 (변경 시 즉시 버린다)
_BOARD_CACHE = None


def _build_board(conn):
    maybe_grant(conn)
    now = now_seoul()
    day = today_str(now)
    profiles = conn.all("SELECT name FROM w3d_profiles")
    # 오늘 도장은 표 하나를 한 번에 읽어 이름별로 나눈다 (프로필 수만큼
    # 같은 질의를 되풀이하던 N+1 제거).
    checked = today_items_map(conn, day)
    status = []
    for p in profiles:
        items = checked.get(p["name"], [])
        status.append({"name": p["name"], "n": len(items),
                       "items": [ITEM_LABEL[i] for i in items],
                       "item_ids": items})
    status.sort(key=lambda s: (-s["n"], s["name"]))
    events = [r["text"] for r in conn.all(
        "SELECT text FROM w3d_board_events ORDER BY id DESC LIMIT 8")]
    pv_index = (now.year * 12 + (now.month - 1)) % len(PV_GOALS)
    # 오늘의 상: 10코어 1등 / 꾸준상 / 음원듣기상
    month = day[:7]
    rows = conn.all(
        "SELECT name, day, item, created_at FROM w3d_checks WHERE day LIKE ?",
        (month + "%",))
    by_name = {}
    for r in rows:
        d = by_name.setdefault(r["name"], {"days": set(), "audio_days": set(),
                                           "audio_first": None})
        d["days"].add(r["day"])
        if r["item"] == "audio":
            d["audio_days"].add(r["day"])
            if r["day"] == day and (d["audio_first"] is None
                                    or r["created_at"] < d["audio_first"]):
                d["audio_first"] = r["created_at"]
    today_first = {}
    for r in rows:
        if r["day"] == day:
            cur = today_first.get(r["name"])
            if cur is None or r["created_at"] > cur:
                today_first[r["name"]] = r["created_at"]
    first = None
    cand = [x for x in status if x["n"] > 0]
    if cand:
        top_n = cand[0]["n"]
        tied = [x for x in cand if x["n"] == top_n]
        tied.sort(key=lambda x: today_first.get(x["name"], "9999"))
        first = {"name": tied[0]["name"], "n": top_n}
    steady = None
    if by_name:
        name, d = max(by_name.items(),
                      key=lambda kv: (len(kv[1]["days"]), kv[0]))
        if d["days"]:
            steady = {"name": name, "days": len(d["days"])}
    audio = None
    acand = [(n, d) for n, d in by_name.items() if d["audio_days"]]
    if acand:
        acand.sort(key=lambda kv: (-len(kv[1]["audio_days"]),
                                   kv[1]["audio_first"] or "9999", kv[0]))
        audio = {"name": acand[0][0], "days": len(acand[0][1]["audio_days"])}
    # 🏆 지난달 시상식 — 매월 1일에 맞춰 화면이 축하 모달을 띄울 수 있게 함께 보낸다
    prev_month = (now.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    prev_awards = _month_awards(conn, prev_month)
    return {
        "day": day,
        "team_total": sum(x["n"] for x in status),
        "today_status": status,
        "events": events,
        "pv_goal": PV_GOALS[pv_index],
        "month_label": "%d월" % now.month,
        "awards": {"first": first, "steady": steady, "audio": audio},
        "prev_awards": {"month": prev_month,
                        "label": "%d월" % int(prev_month[5:7]),
                        "is_first_day": now.day == 1,
                        "items": prev_awards},
    }


# ---------------------------------------------------------------- 라우트
@app.route("/")
def index():
    return send_from_directory(BASE, "index.html")


@app.route("/manifest.json")
def pwa_manifest():
    return send_from_directory(BASE, "manifest.json")


@app.route("/icon-192.png")
@app.route("/icon-512.png")
@app.route("/apple-touch-icon.png")
@app.route("/favicon-32.png")
def pwa_icons():
    import base64

    from flask import Response

    from icons import ICONS

    name = request.path.lstrip("/")
    return Response(
        base64.b64decode(ICONS[name]),
        mimetype="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.route("/sw.js")
def push_service_worker():
    """웹푸시 서비스 워커 — 늘 새 파일을 받도록 캐시하지 않는다."""
    resp = send_from_directory(BASE, "sw.js")
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


@app.route("/push-client.js")
def push_client_script():
    resp = send_from_directory(BASE, "push-client.js")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/static/<path:name>")
def static_file(name):
    """static/ 안의 그림·사진 — 더마존 스탠딩 액자(derma-care-plan.jpg) 등."""
    resp = send_from_directory(os.path.join(BASE, "static"), name)
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/api/health")
def health():
    return jsonify({"ok": True, "app": "wezest-3d", "rev": APP_REV,
                    "db": DB_KIND,
                    "db_error": _DB_ERROR,
                    "pool": ("on" if _POOL is not None else
                             ("off: " + _POOL_ERROR if _POOL_ERROR else "off")),
                    "last_error": globals().get("_LAST_ERROR", "")})


# ------------------------------------------------------- 🔑 기기 토큰(아이디 없이 자동 로그인)
# 이 앱은 비밀번호가 없다.  처음 한 번 이름(닉네임)만 적으면 서버가 이 기기용
# 토큰을 만들어 주고, 브라우저는 그것을 localStorage + 쿠키(약 1년)에 보관한다.
# 다음부터는 그 토큰만 보내면 같은 캐릭터(외형·코인·도장·위치)로 바로 입장한다.
TOKEN_COOKIE = "wezest3d_token"
TOKEN_TTL = 400 * 24 * 3600        # 400일 (크롬이 허용하는 최대치) — 사실상 영구


def token_from_request(data=None):
    """요청에서 기기 토큰을 찾는다 (본문 → 주소 파라미터 → 쿠키 순)."""
    token = ""
    if isinstance(data, dict):
        token = data.get("token") or ""
    if not token:
        token = request.args.get("token") or ""
    if not token:
        token = request.cookies.get(TOKEN_COOKIE) or ""
    return token.strip()[:200] if isinstance(token, str) else ""


def _ua():
    return (request.headers.get("User-Agent") or "")[:200]


def tokens_table(conn):
    """기기 토큰 표 이름 (w3d_device_tokens) — 10코어의 같은 이름 표와 부딪히지 않는다."""
    return w3d_schema.name(conn, "device_tokens")


def issue_token(conn, name, token=""):
    """이 기기의 토큰을 그대로 쓰거나(있으면) 새로 만든다. 토큰 문자열을 돌려준다.

    커밋은 부른 쪽(db() with 블록)이 한 번만 한다 — 예전에는 여기서 따로 커밋해
    입장 한 번에 COMMIT 왕복이 두 번 더 붙었다.
    """
    now = ts_str()
    tbl = tokens_table(conn)
    if token:
        row = conn.one("SELECT name FROM " + tbl + " WHERE token=?", (token,))
        if row:
            if row["name"] != name:      # 같은 기기에서 다른 이름으로 다시 들어온 경우
                conn.execute("UPDATE " + tbl + " SET name=?, seen_at=? WHERE token=?",
                             (name, now, token))
            else:
                conn.execute("UPDATE " + tbl + " SET seen_at=? WHERE token=?", (now, token))
            return token
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO " + tbl + "(token, name, created_at, seen_at, ua)"
        " VALUES(?,?,?,?,?)", (token, name, now, now, _ua()))
    return token


def set_token_cookie(resp, token):
    """브라우저에 토큰을 오래 남긴다 (자바스크립트도 읽을 수 있게 HttpOnly 는 꺼 둔다)."""
    secure = request.is_secure or (
        (request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip() == "https")
    resp.set_cookie(TOKEN_COOKIE, token, max_age=TOKEN_TTL, path="/",
                    samesite="Lax", httponly=False, secure=bool(secure))
    return resp


def last_position(conn, name):
    """이 캐릭터가 마지막으로 있던 자리 (다시 들어오면 그 자리에 서게)."""
    row = conn.one("SELECT x, z, ry FROM w3d_presence WHERE name=?", (name,))
    return _pos_of(row)


def _pos_of(row):
    """w3d_presence 행 → 마지막 자리 (없으면 None)."""
    if not row:
        return None
    return {"x": float(row["x"]), "z": float(row["z"]), "ry": float(row["ry"])}


def pres_position(name):
    """방금까지 라운지에 있던 사람이면 메모리에서 바로 (DB 왕복 없이)."""
    e = _PRES.get(name)
    if e and time.time() - e["updated"] < 20:
        return {"x": e["x"], "z": e["z"], "ry": e["ry"]}
    return None


def login_payload(conn, name, profile_row=None, items=None, last_pos="auto",
                  board_mode="build"):
    """입장/자동 로그인 응답의 공통 부분.

    profile_row 를 넘기면 프로필 조회를 건너뛴다(토큰·프로필을 한 번에 읽은 경우).
    items 를 넘기면 오늘 도장 조회를, last_pos 를 넘기면 마지막 자리 조회를 건너뛴다
    (자동 로그인처럼 한 문장에 다 실어 온 경우).  board_mode="cached" 면 전광판은
    이미 만들어 둔 게 있을 때만 실어 보내고(DB 왕복 없음), 없으면 클라이언트가
    /api/board 로 따로 받는다.
    """
    row = profile_row
    if row is None:
        row = conn.one("SELECT * FROM w3d_profiles WHERE name=?", (name,))
    if not row:
        return None
    if items is None:
        items = today_items(conn, name)
    if last_pos == "auto":
        last_pos = pres_position(name) or last_position(conn, name)
    out = {
        "profile": profile_dict(row),
        "today": {"day": today_str(), "items": items, "n": len(items)},
        "last_pos": last_pos,
    }
    if board_mode == "cached":
        board = board_cached()
        if board is not None:
            out["board"] = board
    else:
        out["board"] = build_board(conn)
    return out


# ------------------------------------------- ⚡ 자동 로그인 한 문장 (PostgreSQL)
# 기기 토큰 → 프로필 → 오늘 도장 → 마지막 자리를 한 번에.  왕복 5번 → 1번.
_SESSION_SQL = """
SELECT p.name, p.cloth, p.hair, p.gender, p.coins, p.owned, p.equipped,
       p.created_at, p.updated_at, t.seen_at AS seen_at,
       (SELECT string_agg(c.item, ',')
          FROM w3d_checks c
         WHERE c.name = p.name AND c.day = %(day)s) AS items,
       pr.x AS last_x, pr.z AS last_z, pr.ry AS last_ry,
       pr.updated AS pres_updated
  FROM {t} t
  LEFT JOIN w3d_profiles p ON p.name = t.name
  LEFT JOIN w3d_presence pr ON pr.name = p.name
 WHERE t.token = %(token)s
"""


def session_items(row):
    got = set((row.get("items") or "").split(",")) - {""}
    return [i for i in ITEM_IDS if i in got]


def session_last_pos(row):
    x = row.get("last_x")
    if x is None:
        return None
    return {"x": float(row["last_x"]), "z": float(row.get("last_z") or 0),
            "ry": float(row.get("last_ry") or 0)}



@app.route("/api/enter", methods=["POST"])
def api_enter():
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    cloth = clean_color(data.get("cloth"), DEFAULT_CLOTH)
    hair = clean_color(data.get("hair"), DEFAULT_HAIR)
    gender = data.get("gender") if data.get("gender") in ("f", "m") else "f"
    token_in = token_from_request(data)
    with db() as conn:
        row, created = ensure_profile(conn, name, cloth, hair, gender)
        token = issue_token(conn, name, token_in)
        items = today_items(conn, name)
        # 🔔 이 사람이 라운지에 마지막으로 있던 시각과 자리 — 한 번에 읽는다.
        #    시각은 '한참 비웠다 돌아왔는지'를 보는 데 쓰고(입장 알림),
        #    자리는 메모리에 없을 때 다시 설 자리로 쓴다.
        seen = conn.one("SELECT x, z, ry, updated FROM w3d_presence WHERE name=?",
                        (name,))
        prev_updated = float(seen["updated"]) if seen else 0.0
        result = {
            "ok": True,
            "created": bool(created),
            "db": DB_KIND,
            "token": token,
            "profile": profile_dict(row),
            "today": {"day": today_str(), "items": items, "n": len(items)},
            "board": build_board(conn),
            "last_pos": pres_position(name) or _pos_of(seen),
        }
    # 🔔 다른 파트너 기기로 "들어왔어요" 알림 — 짧은 새로고침은 push_service 가 거른다
    try:
        push_service.notify_entry(name, prev_updated)
    except Exception:
        traceback.print_exc()
    return set_token_cookie(jsonify(result), token)


@app.route("/api/session", methods=["GET", "POST"])
def api_session():
    """기기 토큰으로 자동 로그인.  토큰이 없거나 모르는 토큰이면 found=false.

    found=true 면 이 기기는 예전에 입장했던 기기라, 입장 화면 없이 그 캐릭터로
    바로 들어간다 (외형·코인·도장·마지막 위치까지 그대로).

    앱을 열 때마다 부르는 곳이라 **왕복 1번**으로 만든다:
      · 기기 토큰·프로필·오늘 도장·마지막 위치를 한 문장(JOIN + 스칼라 서브쿼리)으로
        읽고 autocommit 으로 보내 COMMIT 왕복도 없다(예전 5번 → 1번).
      · 전광판은 캐시에 있으면 같이 실어 보내고, 없으면 클라이언트가 입장과
        동시에 /api/board 로 따로 받는다 (입장을 막지 않는다).
      · last_seen 갱신은 응답을 보낸 뒤 백그라운드 스레드가 맡는다.
    """
    token = token_from_request(body() if request.method == "POST" else None)
    if not token:
        return jsonify(ok=True, found=False)
    day = today_str()
    with db() as conn:
        tbl = tokens_table(conn)
        fast = DB_KIND == "postgres"
        row = None
        if fast:
            try:
                row = conn.one_named(_SESSION_SQL.format(t=tbl),
                                     {"token": token, "day": day})
            except Exception:
                traceback.print_exc()
                fast = False
        if not fast:
            row = _session_row_slow(conn, tbl, token, day)
        if not row:
            return jsonify(ok=True, found=False)
        name = row.get("name")
        if not name:                  # 프로필이 사라졌으면 토큰도 정리한다
            conn.execute("DELETE FROM " + tbl + " WHERE token=?", (token,))
            return jsonify(ok=True, found=False)
        if fast:
            payload = login_payload(
                conn, name, profile_row=row, items=session_items(row),
                last_pos=pres_position(name) or session_last_pos(row),
                board_mode="cached")
        else:
            payload = login_payload(conn, name, profile_row=row,
                                    board_mode="cached")
        if not payload:
            conn.execute("DELETE FROM " + tbl + " WHERE token=?", (token,))
            return jsonify(ok=True, found=False)
        seen = row.get("seen_at") or ""
    if not seen or seen[:13] != ts_str()[:13]:     # 1시간에 한 번만
        _touch_token_seen(tbl, token)
    result = {"ok": True, "found": True, "token": token, "name": name}
    result.update(payload)
    # 🔔 앱을 다시 열어 자동 로그인으로 들어온 것도 다른 파트너에게 알린다.
    #    (한참 비웠다 돌아온 경우만 — 새로고침·짧은 재접속은 push_service 가 거른다)
    try:
        push_service.notify_entry(name, row.get("pres_updated") or 0.0)
    except Exception:
        traceback.print_exc()
    return set_token_cookie(jsonify(result), token)


def _session_row_slow(conn, tbl, token, day):
    """예전 방식(SQLite · 빠른 길이 실패했을 때) — 토큰과 프로필을 한 번에 읽는다."""
    return conn.one("SELECT t.seen_at AS seen_at, p.*,"
                    " (SELECT updated FROM w3d_presence WHERE name=t.name)"
                    " AS pres_updated FROM " + tbl + " t"
                    " LEFT JOIN w3d_profiles p ON p.name=t.name"
                    " WHERE t.token=?", (token,))


def _touch_token_seen(tbl, token):
    """기기 토큰의 마지막 사용 시각을 응답을 보낸 뒤에 적는다 (입장을 막지 않게)."""
    def work():
        try:
            with db() as conn:
                conn.execute("UPDATE " + tbl + " SET seen_at=? WHERE token=?",
                             (ts_str(), token))
        except Exception:
            pass
    threading.Thread(target=work, daemon=True).start()


@app.route("/api/logout", methods=["POST"])
def api_logout():
    """이 기기에서만 로그아웃 — 토큰을 지워 다음 입장은 새 캐릭터로 시작한다."""
    token = token_from_request(body())
    with db() as conn:
        if token:
            conn.execute("DELETE FROM " + tokens_table(conn) + " WHERE token=?",
                         (token,))
    resp = jsonify({"ok": True})
    resp.delete_cookie(TOKEN_COOKIE, path="/")
    return resp


@app.route("/api/restore", methods=["POST"])
def api_restore():
    """기기 백업 복원(서버 DB 초기화 대비). 병합만 하고 기존 기록은 지우지 않는다.

    코인은 큰 쪽, 옷장은 합집합, 도장은 날짜별 합집합으로 복원한다.
    비밀번호 없는 이름 기반 앱이라 본인 기기 백업 복원 용도로만 쓴다.
    """
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    gender = data.get("gender") if data.get("gender") in ("f", "m") else None
    coins = data.get("coins")
    coins = coins if isinstance(coins, int) and not isinstance(coins, bool) else 0
    coins = max(0, min(coins, 100000))
    color_re = re.compile(r"^(cloth|hair)_[0-9a-f]{6}$")
    owned_in = data.get("owned") if isinstance(data.get("owned"), list) else []
    owned_in = [i for i in owned_in[:200] if isinstance(i, str)
                and (i in CATALOG_BY_ID or color_re.match(i))]
    equipped_in = data.get("equipped") if isinstance(data.get("equipped"), dict) else {}
    checks_in = data.get("checks") if isinstance(data.get("checks"), dict) else {}
    with db() as conn:
        row, _created = ensure_profile(conn, name, gender=gender)
        owned = _loads(row["owned"], [])
        for item_id in owned_in:
            if item_id not in owned:
                owned.append(item_id)
        equipped = _loads(row["equipped"], {})
        for kind in ("cloth", "hair", "accessory", "hairstyle", "outfit",
                     "bag"):
            value = equipped_in.get(kind)
            if isinstance(value, str) and value in owned:
                equipped[kind] = value
        cloth = int(equipped["cloth"][6:], 16) if color_re.match(
            equipped.get("cloth") or "") else int(row["cloth"])
        hair = int(equipped["hair"][5:], 16) if color_re.match(
            equipped.get("hair") or "") else int(row["hair"])
        conn.execute(
            "UPDATE w3d_profiles SET coins=CASE WHEN coins<? THEN ? ELSE coins END,"
            " owned=?, equipped=?, cloth=?, hair=?, updated_at=? WHERE name=?",
            (coins, coins, json.dumps(owned), json.dumps(equipped),
             cloth, hair, ts_str(), name))
        today = today_str()
        cutoff = (now_seoul() - timedelta(days=92)).strftime("%Y-%m-%d")
        for day, items in list(checks_in.items())[:92]:
            if not isinstance(day, str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", day):
                continue
            if day < cutoff or day > today or not isinstance(items, list):
                continue
            for item in items[:10]:
                if item in ITEM_LABEL:
                    conn.try_execute(
                        "INSERT INTO w3d_checks(name, day, item, created_at)"
                        " VALUES(?,?,?,?)", (name, day, item, ts_str()))
        row = conn.one("SELECT * FROM w3d_profiles WHERE name=?", (name,))
        items = today_items(conn, name)
        result = {
            "ok": True,
            "profile": profile_dict(row),
            "today": {"day": today, "items": items, "n": len(items)},
            "board": build_board(conn),
        }
    cache_drop(TAG_SHOP, TAG_RANK, TAG_AWARDS)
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
    global _FAST_CHECK
    dry = data.get("dry") is True
    if dry and DB_KIND != "postgres":
        return err("점검(dry) 요청은 PostgreSQL 에서만 쓸 수 있어요.")
    with db() as conn:
        if DB_KIND == "postgres" and _FAST_CHECK:
            failed = ""
            try:
                fast = check_once(conn, name, item, data["checked"], dry=dry)
            except Exception as exc:
                traceback.print_exc()
                _FAST_CHECK = False     # 이 프로세스에서는 예전 방식으로
                failed = "%s: %s" % (exc.__class__.__name__, str(exc)[:160])
                print("[wezest-3d] 도장 한번-쓰기 실패 → 예전 방식으로 전환: %s"
                      % failed, flush=True)
                fast = None
            if fast is not None:
                items, coins, earned, added, removed = fast
                if (added or removed) and not dry:
                    _board_changed()     # 전광판이 바뀐 도장을 바로 보여 주게
                    cache_drop(TAG_RANK, TAG_AWARDS, TAG_SHOP)
                return jsonify({"ok": True, "items": items, "n": len(items),
                                "coins": coins, "earned": earned,
                                "added": added, "removed": removed,
                                "fast": True, "dry": dry})
            if failed and dry:   # 점검 요청이면 실패 이유를 그대로 돌려준다
                return err("도장 처리에 실패했어요: " + failed, 500)
            if dry:      # 점검용 요청은 실제로 쓰지 않는다 (프로필 생성도 안 함)
                return err("점검(dry) 요청은 이 이름으로 처리할 수 없어요.")
        if dry:
            return err("빠른 처리를 쓸 수 없을 때는 점검(dry)을 받지 않아요.", 503)
        ensure_profile(conn, name)
        items, earned = apply_check(conn, name, item, data["checked"])
        result = {"ok": True, "items": items, "n": len(items),
                  "coins": get_coins(conn, name), "earned": earned}
    cache_drop(TAG_RANK, TAG_AWARDS, TAG_SHOP)
    return jsonify(result)


# ---------------------------------------------- 실시간 위치(presence) 메모리 계층
# 하트비트는 3초마다 온다.  그때마다 DB 왕복(이 서버 환경에서는 한 번에 0.7초쯤)을
# 하면 응답이 1~3초 걸려 다른 사람 아바타가 뚝뚝 끊겨 보인다.  이 앱은
# gunicorn 워커 1개(render.yaml `--workers 1`)로 돌기 때문에, 라운지에 있는
# 사람의 위치·말풍선은 프로세스 메모리에 두고 바로 응답한다.
#   · 마지막 자리는 30초에 한 번만 DB 에 저장한다 (다시 들어올 때 그 자리에 서게).
#   · 응원 한마디도 메모리에 쌓아 두고 하트비트가 바로 집어간다(15초).
_PRES = {}             # 이름 -> 위치·말풍선 + 프로필 외형
_PRES_SAVED = {}       # 이름 -> 마지막으로 DB 에 저장한 시각
_CHEERS = {}           # 받는 사람 -> [(시각, id, 보낸 사람)]
_CHEER_SEQ = [0]
_PRES_LOCK = threading.Lock()
PRES_DB_EVERY = 30.0   # 초 — 이 간격으로만 DB 에 쓴다
PRES_KEEP = 120.0      # 초 — 이만큼 조용한 사람은 메모리에서 정리
# 이 시간 안에 신호가 온 사람만 '지금 접속 중'으로 센다. 하트비트가 0.6초(가만히
# 있을 때)~0.2초(움직일 때)라 10초면 열 번 이상 놓친 셈 — 잠깐 끊겨도 남아 있고,
# 정말 나간 사람은 몇 초 안에 숫자에서 빠진다. (앱을 닫으면 leave 신호가 와서 즉시 빠진다.)
PRES_ALIVE = 10.0
# 다른 사람 화면에도 보이는 '앉아서 하는 행동' — 지금은 퀸쿡존 요리 하나.
_PRES_ACTS = {"cook"}


def _pres_public(who, e, now_epoch):
    """다른 사람 아바타 하나를 그리는 데 필요한 값 (위치·높이·자세·외형)."""
    return {"name": who, "x": e["x"], "z": e["z"], "ry": e["ry"],
            "y": e.get("y", 0.0),
            "sitting": e["sitting"], "bike": e["bike"],
            "bubble": e["bubble"], "emote": e["emote"],
            "act": e.get("act", ""),
            "cloth": int(e["cloth"]), "hair": int(e["hair"]),
            "gender": e["gender"], "equipped": e["equipped"],
            "updated": e["updated"]}


def _pres_online(now_epoch):
    """지금 접속 중인 사람 (본인 포함) 이름 목록 — 부른 쪽이 _PRES_LOCK 을 쥐고 있어야 한다."""
    alive = [(who, e) for who, e in _PRES.items()
             if e["updated"] >= now_epoch - PRES_ALIVE]
    alive.sort(key=lambda we: (not we[1].get("sitting"), we[0]))
    return [{"name": who, "bike": bool(e["bike"]), "sitting": bool(e["sitting"]),
             "bubble": e["bubble"]} for who, e in alive]


def _pres_look(row):
    """프로필 행 → 다른 사람 아바타를 그리는 데 필요한 외형 값."""
    equipped = _loads(row["equipped"], {})
    gender = row["gender"] if row["gender"] in ("f", "m") else "f"
    return {"cloth": int(row["cloth"]), "hair": int(row["hair"]),
            "gender": gender,
            "equipped": {"cloth": equipped.get("cloth"),
                         "hair": equipped.get("hair"),
                         "accessory": equipped.get("accessory"),
                         "hairstyle": equipped.get("hairstyle"),
                         "outfit": equipped.get("outfit"),
                         "bag": equipped.get("bag")}}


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
    # y: 자리에 앉았을 때(특히 자전거 안장) 몸이 떠 있는 높이. 다른 사람 화면에서
    # 이 값이 0 으로 고정되면 자전거에 탄 사람이 땅에 박힌 것처럼 보였다.
    y = num("y")
    if y is None:
        y = 0.0
    y = max(-4.0, min(12.0, y))
    bubble = clean_text(data.get("bubble"), 100) or ""
    emote = clean_text(data.get("emote"), 20) or ""
    # act: 자리에 앉아서 하는 행동("cook" = 퀸쿡존에서 요리). 다른 사람 화면도 같이 본다.
    act = clean_text(data.get("act"), 12) or ""
    if act not in _PRES_ACTS:
        act = ""
    now_epoch = time.time()

    # 앱을 닫거나 다른 화면으로 떠날 때 — 숫자에서 바로 빠지게 한다.
    if data.get("leave"):
        with _PRES_LOCK:
            _PRES.pop(name, None)
            _PRES_SAVED.pop(name, None)
            alive = _pres_online(now_epoch)
        # 🔔 나간 시각을 기억해 둔다 — 곧바로 돌아온 새로고침은 조용히, 한참 비웠다
        #    돌아온 입장은 놓치지 않고 알리기 위해서다.  메모리에만 둔다: 퇴장 신호는
        #    앱이 닫힐 때마다 오므로 DB 쓰기까지 더하면 문이 잠겨 늦어질 수 있다.
        push_service.mark_leave(name, now_epoch)
        return jsonify({"ok": True, "online": len(alive), "names": alive,
                        "others": [], "cheers": []})

    # 이 프로세스에서 이 사람의 첫 신호인가 / DB 에 저장할 때가 됐나
    with _PRES_LOCK:
        prev_entry = _PRES.get(name)
        prev_updated = prev_entry["updated"] if prev_entry else 0.0
    need_seed = prev_entry is None
    need_save = (now_epoch - _PRES_SAVED.get(name, 0.0)) >= PRES_DB_EVERY

    look = None
    if need_seed or need_save:
        # DB (어떤 이유로 실패해도 하트비트 자체는 계속 되게 한다)
        try:
            with db() as conn:
                ensure_profile(conn, name)
                if need_seed:
                    prev = conn.one("SELECT updated FROM w3d_presence WHERE name=?",
                                    (name,))
                    prev_updated = float(prev["updated"]) if prev else 0.0
                row = conn.one("SELECT cloth, hair, gender, equipped"
                               " FROM w3d_profiles WHERE name=?", (name,))
                if row:
                    look = _pres_look(row)
                conn.execute(
                    "INSERT INTO w3d_presence(name, x, z, ry, sitting, bike, bubble,"
                    " emote, updated) VALUES(?,?,?,?,?,?,?,?,?)"
                    " ON CONFLICT(name) DO UPDATE SET x=excluded.x, z=excluded.z,"
                    " ry=excluded.ry, sitting=excluded.sitting, bike=excluded.bike,"
                    " bubble=excluded.bubble, emote=excluded.emote,"
                    " updated=excluded.updated",
                    (name, x, z, ry, 1 if data.get("sitting") else 0,
                     1 if data.get("bike") else 0, bubble, emote, now_epoch))
            _PRES_SAVED[name] = now_epoch
        except Exception:
            traceback.print_exc()

    with _PRES_LOCK:
        old = _PRES.get(name) or {}
        info = dict(old)
        info.update({"x": x, "z": z, "y": y, "ry": ry,
                     "sitting": bool(data.get("sitting")),
                     "bike": bool(data.get("bike")),
                     "bubble": bubble, "emote": emote, "act": act,
                     "updated": now_epoch})
        if look:
            info.update(look)
        info.setdefault("cloth", DEFAULT_CLOTH)
        info.setdefault("hair", DEFAULT_HAIR)
        info.setdefault("gender", "f")
        info.setdefault("equipped", {})
        _PRES[name] = info
        if len(_PRES) > 200:
            for gone in [k for k, v in _PRES.items()
                         if now_epoch - v["updated"] > PRES_KEEP]:
                _PRES.pop(gone, None)
        others = [_pres_public(who, e, now_epoch)
                  for who, e in _PRES.items()
                  if who != name and e["updated"] >= now_epoch - PRES_ALIVE]
        online = _pres_online(now_epoch)
        got = _CHEERS.get(name) or []
        cheers = [{"id": cid, "from": who}
                  for (ts, cid, who) in got if ts >= now_epoch - 15]
        if got:
            _CHEERS[name] = [(ts, cid, who) for (ts, cid, who) in got
                             if ts >= now_epoch - 60]
    # 🔔 다른 참가자가 라운지에 새로 들어온 순간이면 (본인을 뺀) 다른 기기로 알림.
    #    하트비트마다는 notify_entry 안에서 걸러진다.
    try:
        push_service.notify_entry(name, prev_updated, now_epoch)
    except Exception:
        traceback.print_exc()
    return jsonify({"ok": True, "others": others, "cheers": cheers,
                    "online": len(online), "names": online})


@app.route("/api/cheer_msg", methods=["POST"])
def api_cheer_msg():
    data = body()
    name = clean_name(data.get("name"))
    to_name = clean_name(data.get("to"))
    if not name or not to_name or name == to_name:
        return err("요청이 올바르지 않아요.")
    now_epoch = time.time()
    with _PRES_LOCK:
        _CHEER_SEQ[0] += 1
        _CHEERS.setdefault(to_name, []).append((now_epoch, _CHEER_SEQ[0], name))
    with db() as conn:
        ensure_profile(conn, name)
        conn.execute(
            "INSERT INTO w3d_cheer_msgs(from_name, to_name, ts)"
            " VALUES(?,?,?)", (name, to_name, now_epoch))
        # 오래된 응원은 가끔만 치운다 (요청마다 지우면 왕복이 하나 더 는다)
        if _CHEER_SEQ[0] % 20 == 0:
            conn.execute("DELETE FROM w3d_cheer_msgs WHERE ts<?",
                         (now_epoch - 3600,))
    return jsonify({"ok": True})


@app.route("/api/board")
def api_board():
    # 한 번 만든 전광판은 12초 동안 그대로 준다 — 이 왕복이 3초에 한 번씩
    # DB 까지 다녀오던 것을 대부분 없앤다(도장을 찍으면 즉시 버리므로 최신).
    board = board_cached()
    if board is None:
        with db() as conn:
            board = build_board(conn)
    return jsonify({"ok": True, "board": board})


# ---------------------------------------------------------------- 피드
def _comment_dict(row):
    return {"id": int(row["id"]), "post_id": int(row["post_id"]),
            "name": row["name"], "text": row["text"], "ts": row["ts"]}


def _post_dict(conn, row, likes=None, comments=None):
    if likes is None:
        likes = conn.all("SELECT name FROM w3d_feed_likes WHERE post_id=? ORDER BY name",
                         (row["id"],))
    liked_by = [r["name"] for r in likes]
    if comments is None:
        comments = conn.all(
            "SELECT * FROM w3d_feed_comments WHERE post_id=? ORDER BY id",
            (row["id"],))
    return {"id": int(row["id"]), "name": row["name"], "text": row["text"],
            "photo": row["photo"], "kind": row["kind"], "ts": row["ts"],
            "likes": len(liked_by), "liked_by": liked_by,
            "comments": [_comment_dict(c) for c in comments],
            "comment_count": len(comments)}


def _likes_map(conn, ids):
    """글 여러 개의 좋아요를 한 번에 읽어 {글id: [{name}…]} 로."""
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    out = {}
    for r in conn.all("SELECT post_id, name FROM w3d_feed_likes WHERE post_id IN ("
                      + marks + ") ORDER BY name", tuple(ids)):
        out.setdefault(int(r["post_id"]), []).append({"name": r["name"]})
    return out


def _comments_map(conn, ids):
    """글 여러 개의 댓글을 한 번에 읽어 {글id: [행…]} 로 (글마다 묻지 않는다)."""
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    out = {}
    for r in conn.all("SELECT * FROM w3d_feed_comments WHERE post_id IN ("
                      + marks + ") ORDER BY id", tuple(ids)):
        out.setdefault(int(r["post_id"]), []).append(r)
    return out


@app.route("/api/feed", methods=["GET"])
def api_feed_list():
    month = month_str()

    def build():
        with db() as conn:
            rows = conn.all(
                "SELECT * FROM w3d_feed_posts WHERE month=? ORDER BY id DESC LIMIT 100",
                (month,))
            ids = [int(r["id"]) for r in rows]
            like_map = _likes_map(conn, ids)
            comment_map = _comments_map(conn, ids)
            return [_post_dict(conn, r, like_map.get(int(r["id"]), []),
                               comment_map.get(int(r["id"]), []))
                    for r in rows]

    return jsonify({"ok": True,
                    "posts": memo_photos(TAG_FEED, month, 10, build)})


@app.route("/api/feed", methods=["POST"])
def api_feed_create():
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    # 10코어 판에서 오늘 기록을 요약해 피드로 공유하면 100자를 넘는다.
    text = clean_text(data.get("text"), 400)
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
            "INSERT INTO w3d_feed_posts(name, text, photo, kind, day, month, ts)"
            " VALUES(?,?,?,?,?,?,?)",
            (name, text, photo, kind, today_str(), month_str(), ts_str()))
        earned = 0
        if kind == "cert" and len(today_items(conn, name)) == 10:
            earned = award_coins(conn, name, today_str(), "cert10", 10)
        row = conn.one("SELECT * FROM w3d_feed_posts WHERE id=?", (post_id,))
        result = {"ok": True, "post": _post_dict(conn, row),
                  "coins": get_coins(conn, name), "earned": earned}
    cache_drop(TAG_FEED, TAG_ALBUM)   # 사진이 달린 글이면 사진첩 목록도 바로 새로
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
        if not conn.one("SELECT id FROM w3d_feed_posts WHERE id=?", (post_id,)):
            return err("게시물을 찾을 수 없어요.", 404)
        existing = conn.one(
            "SELECT name FROM w3d_feed_likes WHERE post_id=? AND name=?",
            (post_id, name))
        if existing:
            conn.execute(
                "DELETE FROM w3d_feed_likes WHERE post_id=? AND name=?",
                (post_id, name))
            liked = False
        else:
            conn.execute(
                "INSERT INTO w3d_feed_likes(post_id, name) VALUES(?,?)",
                (post_id, name))
            liked = True
        count = conn.one(
            "SELECT COUNT(*) AS c FROM w3d_feed_likes WHERE post_id=?",
            (post_id,))
        result = {"ok": True, "likes": int(count["c"]), "liked": liked}
    cache_drop(TAG_FEED, TAG_AWARDS)
    return jsonify(result)


@app.route("/api/feed/delete", methods=["POST"])
def api_feed_delete():
    """피드 글 지우기 — 팀이 함께 쓰는 게시판이라 누구나 지울 수 있다.
    (화면에서는 두 번 눌러야 지워진다.) 글에 달린 좋아요·댓글도 같이 지운다."""
    data = body()
    name = clean_name(data.get("name"))
    post_id = data.get("id")
    if not name:
        return err("이름을 입력해주세요.")
    if isinstance(post_id, bool) or not isinstance(post_id, int):
        return err("게시물 id가 필요해요.")
    with db() as conn:
        if not conn.one("SELECT id FROM w3d_feed_posts WHERE id=?", (post_id,)):
            return err("게시물을 찾을 수 없어요.", 404)
        conn.execute("DELETE FROM w3d_feed_comments WHERE post_id=?", (post_id,))
        conn.execute("DELETE FROM w3d_feed_likes WHERE post_id=?", (post_id,))
        conn.execute("DELETE FROM w3d_feed_posts WHERE id=?", (post_id,))
    cache_drop(TAG_FEED, TAG_AWARDS, TAG_ALBUM)
    return jsonify({"ok": True, "id": post_id})


@app.route("/api/feed/comment", methods=["POST"])
def api_feed_comment():
    """피드 글에 댓글 달기 (200자까지)."""
    data = body()
    name = clean_name(data.get("name"))
    post_id = data.get("id")
    if not name:
        return err("이름을 입력해주세요.")
    if isinstance(post_id, bool) or not isinstance(post_id, int):
        return err("게시물 id가 필요해요.")
    text = clean_text(data.get("text"), 200)
    if text is None:
        return err("내용이 올바르지 않아요.")
    if not text:
        return err("댓글을 적어주세요.")
    with db() as conn:
        ensure_profile(conn, name)
        if not conn.one("SELECT id FROM w3d_feed_posts WHERE id=?", (post_id,)):
            return err("게시물을 찾을 수 없어요.", 404)
        cid = conn.insert_id(
            "INSERT INTO w3d_feed_comments(post_id, name, text, ts) VALUES(?,?,?,?)",
            (post_id, name, text, ts_str()))
        row = conn.one("SELECT * FROM w3d_feed_comments WHERE id=?", (cid,))
        result = {"ok": True, "comment": _comment_dict(row)}
    cache_drop(TAG_FEED)
    return jsonify(result)


@app.route("/api/feed/comment/delete", methods=["POST"])
def api_feed_comment_delete():
    """댓글 지우기 — 쓴 사람, 또는 그 글을 쓴 사람이 지울 수 있다."""
    data = body()
    name = clean_name(data.get("name"))
    cid = data.get("id")
    if not name:
        return err("이름을 입력해주세요.")
    if isinstance(cid, bool) or not isinstance(cid, int):
        return err("댓글 id가 필요해요.")
    with db() as conn:
        row = conn.one("SELECT * FROM w3d_feed_comments WHERE id=?", (cid,))
        if not row:
            return err("댓글을 찾을 수 없어요.", 404)
        post = conn.one("SELECT name FROM w3d_feed_posts WHERE id=?",
                        (row["post_id"],))
        if row["name"] != name and (not post or post["name"] != name):
            return err("내 댓글이나 내 글에 달린 댓글만 지울 수 있어요.", 403)
        conn.execute("DELETE FROM w3d_feed_comments WHERE id=?", (cid,))
    cache_drop(TAG_FEED)
    return jsonify({"ok": True})


# ---------------------------------------------------------------- 사진첩·소원
@app.route("/api/album", methods=["GET"])
def api_album_list():
    """사진첩 — 사진첩에 올린 사진 + 피드(사진 찍기·인증샷 포함)에 사진으로 올라온 글.

    예전에는 사진첩 표(w3d_album)만 보여 줘, 피드로 올린 사진은 사진첩에서
    아예 보이지 않았다.  지금은 둘을 합쳐 최신순으로 돌려준다(같은 사진이 양쪽에
    있으면 사진첩 것을 한 번만).  → 사진을 어느 길로 올려도 사진첩을 열면 바로 보인다.
    """
    def photo_key(value):
        return hashlib.sha1((value or "").encode("utf-8")).hexdigest()

    def build():
        with db() as conn:
            rows = conn.all("SELECT * FROM w3d_album ORDER BY id DESC LIMIT 100")
            feed = conn.all(
                "SELECT id, name, photo, text, ts FROM w3d_feed_posts"
                " WHERE photo IS NOT NULL AND photo<>'' ORDER BY id DESC LIMIT 100")
            out = []
            seen = set()
            for r in rows:
                photo = r["photo"] or ""
                seen.add(photo_key(photo))
                out.append({"id": int(r["id"]), "name": r["name"],
                            "photo": photo, "caption": r["caption"] or "",
                            "ts": r["ts"], "src": "album"})
            for r in feed:
                photo = r["photo"] or ""
                key = photo_key(photo)
                if key in seen:
                    continue
                seen.add(key)
                out.append({"id": int(r["id"]), "name": r["name"],
                            "photo": photo, "caption": r["text"] or "",
                            "ts": r["ts"], "src": "feed"})
            out.sort(key=lambda x: str(x["ts"]), reverse=True)
            return out[:120]

    return jsonify({"ok": True, "photos": memo_photos(TAG_ALBUM, "all", 30, build)})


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
            "INSERT INTO w3d_album(name, photo, caption, ts) VALUES(?,?,?,?)",
            (name, photo, caption, ts_str()))
        row = conn.one("SELECT * FROM w3d_album WHERE id=?", (photo_id,))
        result = {"ok": True, "photo": {
            "id": int(row["id"]), "name": row["name"], "photo": row["photo"],
            "caption": row["caption"], "ts": row["ts"]}}
    cache_drop(TAG_ALBUM)
    return jsonify(result)


def _wish_list(conn, month=None):
    """이번 달 소원 + 기도 명단.  예전에는 소원마다 기도를 따로 읽어
    N+1(소원 100개면 101문장)이었다 → 지금은 문장 2개."""
    month = month or month_str()
    rows = conn.all(
        "SELECT * FROM w3d_wishes WHERE ts LIKE ? ORDER BY id DESC LIMIT 100",
        (month + "-%",))
    if not rows:
        return []
    ids = [int(r["id"]) for r in rows]
    marks = ",".join("?" for _ in ids)
    prays = {}
    for x in conn.all(
            "SELECT wish_id, name FROM w3d_wish_prays WHERE wish_id IN ("
            + marks + ") ORDER BY ts", tuple(ids)):
        prays.setdefault(int(x["wish_id"]), []).append(x["name"])
    out = []
    for r in rows:
        names = prays.get(int(r["id"]), [])
        out.append({"id": int(r["id"]), "name": r["name"],
                    "text": r["text"], "ts": r["ts"], "prays": names,
                    "pray_count": len(names)})
    return out


@app.route("/api/wishes", methods=["GET"])
def api_wishes_list():
    month = month_str()

    def build():
        with db() as conn:
            return _wish_list(conn, month)

    return jsonify({"ok": True, "wishes": memo_read(TAG_WISHES, month, 15, build)})


@app.route("/api/wishes", methods=["POST"])
def api_wishes_create():
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    text = clean_text(data.get("text"), 80)
    if not text:
        return err("소원을 입력해주세요.")
    with db() as conn:
        ensure_profile(conn, name)
        month = month_str()
        mine = conn.one(
            "SELECT COUNT(*) AS c FROM w3d_wishes WHERE name=? AND ts LIKE ?",
            (name, month + "-%"))
        if int(mine["c"]) >= 5:
            return err("이번 달 소원은 5개까지 달 수 있어요.")
        wish_id = conn.insert_id(
            "INSERT INTO w3d_wishes(name, text, ts) VALUES(?,?,?)",
            (name, text, ts_str()))
        # 하루 첫 소원 코인 10~20 (사람·날짜로 결정되는 값)
        seed = sum(ord(c) for c in (name + today_str()))
        earned = award_coins(conn, name, today_str(), "wish",
                             10 + seed % 11)
        row = conn.one("SELECT * FROM w3d_wishes WHERE id=?", (wish_id,))
        result = {"ok": True, "earned": earned,
                  "coins": get_coins(conn, name), "wish": {
            "id": int(row["id"]), "name": row["name"], "text": row["text"],
            "ts": row["ts"], "prays": [], "pray_count": 0}}
    cache_drop(TAG_WISHES)
    return jsonify(result)


# ---------------------------------------------------------------- 순위
@app.route("/api/rankings")
def api_rankings():
    now = now_seoul()
    day, month = today_str(now), month_str(now)

    def build():
        with db() as conn:
            maybe_grant(conn)
            names = [r["name"] for r in conn.all("SELECT name FROM w3d_profiles")]
            # 이번 달 도장을 한 문장으로 받아 오늘치도 함께 센다 (예전엔 오늘·이번달
            # 두 번 질의했다).  프로필·도장·어워드 = 3문장.
            totals = {n: 0 for n in names}
            today_n = {n: 0 for n in names}
            per_item = {i: {} for i in ITEM_IDS}
            for r in conn.all(
                    "SELECT name, item, day FROM w3d_checks WHERE day LIKE ?",
                    (month + "-%",)):
                totals[r["name"]] = totals.get(r["name"], 0) + 1
                per_item[r["item"]][r["name"]] = \
                    per_item[r["item"]].get(r["name"], 0) + 1
                if r["day"] == day:
                    today_n[r["name"]] = today_n.get(r["name"], 0) + 1
            today = [{"name": n, "n": today_n.get(n, 0)} for n in names]
            today.sort(key=lambda s: (-s["n"], s["name"]))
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
                "SELECT month, name FROM w3d_awards ORDER BY month DESC LIMIT 1")
            prev_month = (now.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
            prev_awards = _month_awards(conn, prev_month)
        return {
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
            "prev_awards": {"month": prev_month,
                            "label": "%d월" % int(prev_month[5:7]),
                            "is_first_day": now.day == 1,
                            "items": prev_awards},
        }

    return jsonify(memo_read(TAG_RANK, day, 12, build))


# ---------------------------------------------------------------- 상점
@app.route("/api/shop", methods=["GET"])
def api_shop():
    name = clean_name(request.args.get("name"))
    if not name:
        return err("이름을 입력해주세요.")

    def build():
        with db() as conn:
            row, _created = ensure_profile(conn, name)
            profile = profile_dict(row)
        return {"ok": True, "coins": profile["coins"],
                "gender": profile["gender"],
                "owned": profile["owned"],
                "equipped": profile["equipped"], "items": CATALOG}

    return jsonify(memo_read(TAG_SHOP, name, 20, build))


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
        return err("이 상품은 구매할 수 없어요.")
    with db() as conn:
        row, _created = ensure_profile(conn, name)
        profile = profile_dict(row)
        if not gender_ok(item, profile["gender"]):
            return err("이 상품은 다른 성별 캐릭터용이에요.")
        if item_id in profile["owned"]:
            return err("이미 보유한 상품이에요.", 409)
        if profile["coins"] < item["price"]:
            return err("코인이 부족해요. (보유 %d, 가격 %d)"
                       % (profile["coins"], item["price"]))
        conn.execute(
            "UPDATE w3d_profiles SET coins=coins-?, updated_at=? WHERE name=?",
            (item["price"], ts_str(), name))
        owned = profile["owned"] + [item_id]
        save_wardrobe(conn, name, owned=owned)
        result = {"ok": True, "coins": get_coins(conn, name),
                  "owned": owned}
    cache_drop(TAG_SHOP)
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
        if item_id in ("accessory_none", "bag_none"):
            equipped[item_id.split("_")[0]] = None
        else:
            item = CATALOG_BY_ID.get(item_id)
            if not item:
                return err("알 수 없는 상품이에요.", 404)
            if item_id not in profile["owned"]:
                return err("보유하지 않은 상품이에요. 먼저 구매해주세요.", 403)
            if not gender_ok(item, profile["gender"]):
                return err("이 상품은 다른 성별 캐릭터용이에요.")
            equipped[item["kind"]] = item_id
            if item["kind"] == "cloth":
                cloth = item["color"]
            elif item["kind"] == "hair":
                hair = item["color"]
        conn.execute(
            "UPDATE w3d_profiles SET cloth=?, hair=?, updated_at=? WHERE name=?",
            (cloth, hair, ts_str(), name))
        save_wardrobe(conn, name, equipped=equipped)
        result = {"ok": True, "equipped": equipped,
                  "cloth": cloth, "hair": hair}
    cache_drop(TAG_SHOP)
    return jsonify(result)


# ---------------------------------------------------------------- soop·후기·굿모닝
def _attendance(conn, day):
    rows = conn.all(
        "SELECT name, mode FROM w3d_soop_attendance WHERE day=? ORDER BY name",
        (day,))
    return [{"name": r["name"], "mode": r["mode"]} for r in rows]


@app.route("/api/soop", methods=["GET"])
def api_soop_list():
    day = today_str()

    def build():
        with db() as conn:
            return _attendance(conn, day)

    return jsonify({"ok": True,
                    "attendance": memo_read(TAG_SOOP, day, 15, build)})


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
        cur = conn.one(
            "SELECT mode FROM w3d_soop_attendance WHERE name=? AND day=?",
            (name, today_str()))
        if cur and cur["mode"] == mode:
            conn.execute(
                "DELETE FROM w3d_soop_attendance WHERE name=? AND day=?",
                (name, today_str()))
        else:
            conn.execute(
                "INSERT INTO w3d_soop_attendance(name, day, mode, ts)"
                " VALUES(?,?,?,?) ON CONFLICT(name, day)"
                " DO UPDATE SET mode=excluded.mode, ts=excluded.ts",
                (name, today_str(), mode, ts_str()))
        result = {"ok": True, "attendance": _attendance(conn, today_str())}
    cache_drop(TAG_SOOP)
    return jsonify(result)


@app.route("/api/review", methods=["POST"])
def api_review():
    data = body()
    name = clean_name(data.get("name"))
    if not name:
        return err("이름을 입력해주세요.")
    text = clean_text(data.get("text"), 100)
    if not text:
        return err("후기를 입력해주세요.")
    with db() as conn:
        ensure_profile(conn, name)
        conn.insert_id(
            "INSERT INTO w3d_reviews(name, text, day, ts) VALUES(?,?,?,?)",
            (name, text, today_str(), ts_str()))
        items, earned = apply_check(conn, name, "meeting", True)
        earned += award_coins(conn, name, today_str(), "review", 5)
        result = {"ok": True, "items": items, "n": len(items),
                  "coins": get_coins(conn, name), "earned": earned}
    cache_drop(TAG_REVIEWS, TAG_RANK, TAG_AWARDS)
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
            "SELECT name FROM w3d_goodmorning WHERE name=? AND day=?",
            (name, today_str())) is not None
        if not already:
            conn.execute(
                "INSERT INTO w3d_goodmorning(name, day, ts) VALUES(?,?,?)",
                (name, today_str(), ts_str()))
    return jsonify({"ok": True, "already": already})


# ---------------------------------------------------------------- AI 제품 상담
#
# 세 겹으로 답한다.
#   1) 실시간 조회 — amway.co.kr 검색·상세 페이지에서 지금 파는 제품 이름·가격·PV/BV를
#      읽어 온다 (r.jina.ai 를 거쳐서. 사이트가 봇을 막아 직접 요청은 캡차로 떨어진다).
#      3~4초 타임아웃 + 6시간 캐시. 실패하면 조용히 건너뛰고 아래 2)·3) 만으로 답한다.
#   2) LLM — OPENAI_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY 가 환경에 있으면
#      대화 맥락을 이어 붙여 상담사 답변을 만든다.
#   3) 내장 상담 지식 — 키가 없거나 LLM 이 실패해도 한두 줄로 끝내지 않는다.
#      질문 의도(효능·성분·섭취법·대상·비교·가격/PV·주의사항)와 실시간 조회 결과,
#      이전 대화의 제품을 엮어 '핵심 → 특징 → 먹는 법 → 주의 → 조합 → 다음 질문'
#      순서의 구조화된 답을 만든다.
import urllib.parse

_ASK_HISTORY = 6                  # 이어서 쓰는 최근 대화 수(질문+답 한 쌍 = 2)
_ASK_LIVE_TTL = 6 * 3600          # 제품 조회 결과 캐시
_ASK_LIVE_MISS_TTL = 300          # 실패는 5분만 기억한다(일시적 막힘을 6시간 끌고 가지 않게)
_ASK_LIVE_TIMEOUT = 3.5           # 한 번의 조회에 기다리는 시간
_ASK_LLM_TIMEOUT = 14
_ASK_LIVE_LOCK = threading.Lock()
_ASK_LIVE_CACHE = {}              # 검색어 → (받은 시각, 결과, 캐시 유효시간)
_ASK_LIVE_PACE = [0.0]            # 마지막 조회 예약 시각 — r.jina.ai 는 짧은 간격에 여러 번 오면 429
_ASK_PAGE_CACHE = {}              # 상세 페이지 URL → (받은 시각, PV/BV)


# --- 내장 상담 지식 ---------------------------------------------------------
#   이름·별칭·구성은 한국암웨이 공식 사이트에서 확인한 것을 기준으로 적었다.
#   가격·PV·BV 는 여기 적지 않는다 — 항상 실시간 조회로만 말한다(바뀌기 때문).
_ASK_PRODUCTS = [
 {"name": "더블엑스", "search": "더블엑스", "cat": "영양제",
  "alias": ["더블엑스", "더블 엑스", "double x", "종합비타민", "멀티비타민", "뉴트리라이트 종합"],
  "gist": "비타민·미네랄·식물영양소를 한 번에 챙기는 뉴트리라이트 기본 종합 영양제예요.",
  "features": ["3팩 구성 — 멀티비타민 · 멀티미네랄 · 식물영양소",
               "31일분(124정×3팩)과 10일분(20포) 두 가지",
               "팩이 나뉘어 있어 매일 챙기기 편해요"],
  "howto": "하루 1회, 팩마다 1정씩 식사 직후 물과 함께 드세요. 10 데이즈는 하루 2포로 간편하게 먹는 구성이에요.",
  "cautions": ["임신·수유 중이거나 약을 드시면 먼저 전문가와 상담하세요",
               "지용성 비타민이 들어 있어 정해진 양을 넘기지 마세요",
               "개봉 후에는 습기 없는 곳에 보관하세요"],
  "pairs": ["뉴트리 마린 오메가-3", "칼맥 디", "프로바이오틱스"],
  "target": "식사가 불규칙하거나 외식이 많은 분, 영양제를 처음 시작하는 분",
  "tip": "매달 같은 날 오는 스마트오더(리필)가 본품보다 저렴해요."},
 {"name": "이스프링", "search": "이스프링", "cat": "빅제품 · 정수기",
  "alias": ["이스프링", "espring", "정수기", "물맛", "수돗물"],
  "gist": "탄소 필터와 UV 램프로 불순물과 미생물을 줄이면서 미네랄은 남기는 정수기예요.",
  "features": ["탄소 필터 + UV 램프 2단 정수",
               "미네랄을 남기는 방식이라 물맛이 부드러워요",
               "것모닝 물 한 잔도 이스프링 물로 시작하면 좋아요"],
  "howto": "설치 후 필터 교체 시기(사용량 기준)를 꼭 확인하세요. 오래 안 쓸 때는 물을 조금 흘려 보낸 뒤 드세요.",
  "cautions": ["필터를 오래 방치하면 정수 성능이 떨어져요",
               "설치·수리는 고객센터(1588-0080)로 예약하세요"],
  "pairs": ["뉴트리 파이토 푸로틴", "디쉬 드랍스"],
  "target": "생수 사 오는 게 번거롭거나 물맛이 고민인 가정",
  "tip": "렌탈이 아니라 구매 제품이라 필터만 사서 계속 쓰는 구조예요."},
 {"name": "엣모스피어 스카이", "search": "엣모스피어", "cat": "빅제품 · 공기청정기",
  "alias": ["엣모스피어", "atmosphere", "공기청정기", "미세먼지", "공기"],
  "gist": "헤파 필터로 미세먼지·냄새·알레르기 유발 물질을 걸러 주는 공기청정기예요.",
  "features": ["헤파 필터 방식", "거실·침실 등 쓰는 공간 크기에 맞춰 고르면 좋아요",
               "필터를 갈아 주는 주기가 성능을 좌우해요"],
  "howto": "창문을 닫고 쓰되 하루 한두 번은 환기하세요. 필터 교체 표시가 뜨면 바로 갈아 주세요.",
  "cautions": ["필터를 오래 쓰면 오히려 냄새가 날 수 있어요",
               "설치·점검은 고객센터로 예약하세요"],
  "pairs": ["옵티미스트"],
  "target": "미세먼지가 심한 지역, 알레르기가 있는 가정",
  "tip": "겨울엔 가습기(옵티미스트)와 함께 두면 쾌적해요."},
 {"name": "옵티미스트", "search": "옵티미스트", "cat": "빅제품 · 가습기",
  "alias": ["옵티미스트", "optimist", "가습기", "습도", "가습"],
  "gist": "겨울철 건조할 때 쓰는 가습기예요. 미세 수분을 내보내 방 안을 촉촉하게 해줘요.",
  "features": ["워셔블 필터를 씻어 쓰는 방식이라 위생 관리가 쉬워요",
               "넓은 공간용이라 거실에 두기 좋아요",
               "필터는 따로 사서 갈아 끼워요(워셔블 필터 별매)"],
  "howto": "물은 매일 갈아 주고, 필터는 주기적으로 씻어 완전히 말린 뒤 끼우세요. 습도는 40~60%가 적당해요.",
  "cautions": ["물을 오래 두면 세균이 번식할 수 있어요",
               "과습은 곰팡이 원인이 되니 습도계를 함께 보세요"],
  "pairs": ["엣모스피어 스카이"],
  "target": "겨울에 방이 건조하거나 아이·노약자가 있는 가정",
  "tip": "겨울 프로모션(안심촉촉)이 자주 열려요 — 게시판의 이달 프로모션을 같이 보세요."},
 {"name": "리플렉서 1699", "search": "리플렉서", "cat": "빅제품 · 발마사지기",
  "alias": ["리플렉서", "리플렉스", "1699", "발마사지", "발바닥", "다리피로"],
  "gist": "발바닥과 종아리를 주물러 주는 발마사지기예요. 하루 종일 서서 일한 날 저녁에 좋아요.",
  "features": ["발 전체를 감싸 압을 주는 방식", "라운지 리플렉서존에서 10분 체험할 수 있어요",
               "스마트페이로 결제하면 구성이 달라져요"],
  "howto": "하루 10~15분, 발이 아프지 않은 세기로 쓰세요. 라운지에서 10분 타이머로 체험하면 제품 애용 코어도 함께 찍혀요.",
  "cautions": ["당뇨·혈관 질환이 있으면 세기와 시간을 전문가와 상의하세요",
               "식후 바로는 피하고 자기 전이 편해요"],
  "pairs": ["칼맥 디"],
  "target": "서서 일하는 분, 다리 붓기와 발 피로가 고민인 분",
  "tip": "라운지 리플렉서존에서 먼저 체험해 보고 결정하면 실패가 적어요."},
 {"name": "더마아키텍트", "search": "더마아키텍트", "cat": "빅제품 · 피부 홈케어",
  "alias": ["더마아키텍트", "더마", "derma", "피부", "탄력", "리프팅", "홈케어 기기"],
  "gist": "집에서 피부 결과 탄력 관리를 돕는 홈케어 라인이에요. 비싼 관리를 매일 짧게 하는 쪽이에요.",
  "features": ["집에서 하는 데일리 케어", "함께 쓰는 스킨케어 제품과 조합이 중요해요",
               "라운지 더마존에서 10분 케어로 체험할 수 있어요"],
  "howto": "세안 후 화장수로 피부를 정돈하고, 정해진 순서대로 짧게 쓰세요. 매일 같은 시간이 효과적이에요.",
  "cautions": ["자극이 느껴지면 세기를 낮추고 휴지하세요",
               "피부 질환이 있으면 피부과 상담이 먼저예요"],
  "pairs": ["아티스트리 스킨케어"],
  "target": "집에서 꾸준히 피부 관리를 하고 싶은 분",
  "tip": "라운지 더마존 10분 타이머로 체험하고 후기를 남기면 코인도 쌓여요."},
 {"name": "밸런스 위드인", "search": "밸런스 위드인", "cat": "영양제 · 장 건강",
  "alias": ["밸런스 위드인", "밸런스위드인", "슬림핏", "balans within"],
  "gist": "장 건강·체형 관리를 위해 나뉜 마이크로바이옴 라인이에요.",
  "features": ["이뮤니티 (30캡슐, 30일분) · 슬림핏 (30캡슐, 30일분) · 더블유 (30포, 30일분)",
               "프로바이오틱스와는 다른 라인이라 목적에 맞춰 고르면 좋아요"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요. 캡슐은 물과 함께, 포는 그대로 또는 물과 함께 드시면 돼요.",
  "cautions": ["질환이 있거나 약을 드시면 전문가와 상담하세요",
               "처음엔 가스가 찰 수 있어요 — 며칠 지나면 대개 괜찮아져요"],
  "pairs": ["프로바이오틱스", "뉴트리 화이버 파우더"],
  "target": "장 건강을 챙기면서 체형 관리도 같이 하고 싶은 분",
  "tip": "같은 장 건강 라인이라도 목적에 따라 이뮤니티·슬림핏·더블유로 나뉘어요."},
 {"name": "뉴트리 파이토 푸로틴", "search": "푸로틴", "cat": "영양제 · 단백질",
  "alias": ["푸로틴", "프로틴", "단백질", "굿모닝", "것모닝", "쉐이크"],
  "gist": "식물성 단백질 쉐이크예요. 아침 대용이나 운동 후 한 잔으로 든든하게 챙기기 좋아요.",
  "features": ["450g·900g·스틱(14포) 구성", "녹차맛·하이드라 액티브 등 종류가 있어요",
               "물이나 우유에 타서 마시는 방식"],
  "howto": "한 번에 1~2스푼(제품 표기 기준)을 물 200~250ml에 타서 드세요. 아침 대용이면 과일·견과를 곁들이면 든든해요.",
  "cautions": ["단백질을 처음 늘릴 때는 물을 충분히 드세요",
               "신장 질환이 있으면 단백질 양을 전문가와 상의하세요"],
  "pairs": ["더블엑스", "프로바이오틱스"],
  "target": "아침을 거르는 분, 운동 후 단백질이 필요한 분",
  "tip": "것모닝 카페처럼 아침에 한 잔으로 시작하면 10코어의 아침 루틴이 돼요."},
 {"name": "밀크씨슬 이엑스", "search": "밀크씨슬", "cat": "영양제 · 간 건강",
  "alias": ["밀크씨슬", "간", "숙취", "간 건강"],
  "gist": "간 건강 관리에 쓰는 밀크씨슬 제품이에요. 술자리가 잦거나 피로가 오래 갈 때 살펴보세요.",
  "features": ["60정 30일분 구성", "밀크씨슬 추출물 기반"],
  "howto": "하루 2정을 물과 함께, 식후에 드세요(제품 표기 확인).",
  "cautions": ["술을 줄이는 게 먼저예요 — 영양제로 대신할 수 없어요",
               "간 질환으로 치료 중이면 전문가와 상의하세요"],
  "pairs": ["더블엑스"],
  "target": "회식이 잦은 분, 피로가 잘 안 풀리는 분",
  "tip": "술 마시는 날만 몰아 먹기보다 매일 같은 시간이 좋아요."},
 {"name": "이뮤니티 에키네시아", "search": "에키네시아", "cat": "영양제 · 면역",
  "alias": ["에키네시아", "면역", "감기", "환절기"],
  "gist": "환절기 면역 건강이 신경 쓰일 때 찾는 에키네시아 제품이에요.",
  "features": ["14포(14일분)·56포(56일분) 구성", "포로 나와 있어 물에 타 먹기 편해요"],
  "howto": "하루 1포를 물에 타서 드세요. 컨디션이 떨어지는 시기에 짧게 집중해서 쓰는 편이에요.",
  "cautions": ["국화과 식물 알레르기가 있으면 피하세요",
               "면역 억제제를 복용 중이면 전문가와 상의하세요"],
  "pairs": ["더블엑스", "프로바이오틱스"],
  "target": "환절기마다 감기에 잘 걸리는 분",
  "tip": "증상이 생긴 뒤보다 컨디션이 흔들릴 때 미리 챙기는 쪽이에요."},
 {"name": "프로바이오틱스", "search": "프로바이오틱스", "cat": "영양제 · 장 건강",
  "alias": ["프로바이오틱스", "유산균", "장", "소화", "변비", "마이크로바이옴"],
  "gist": "장 건강을 위한 유산균 제품이에요. 소화가 더부룩하거나 배변이 불규칙할 때 살펴보세요.",
  "features": ["30포(30일분)·90포 구성", "마이크로바이옴 2는 다른 라인이라 비교해 고르면 좋아요"],
  "howto": "하루 1포를 물과 함께 드세요. 빈속보다 식후가 편한 분이 많아요.",
  "cautions": ["처음엔 가스가 찰 수 있어요 — 며칠 지나면 대개 괜찮아져요",
               "면역이 많이 떨어진 분은 전문가와 상의하세요"],
  "pairs": ["더블엑스", "뉴트리 파이토 푸로틴"],
  "target": "소화가 더부룩한 분, 배변이 불규칙한 분",
  "tip": "물과 식이섬유를 같이 챙기면 체감이 빨라요."},
 {"name": "칼맥 디", "search": "칼맥", "cat": "영양제 · 뼈 건강",
  "alias": ["칼맥", "칼맥 디", "칼슘", "마그네슘", "뼈", "관절"],
  "gist": "칼슘·마그네슘·비타민D를 함께 챙기는 뼈 건강 제품이에요.",
  "features": ["120정(30일분)·360정(90일분) 구성", "칼슘 흡수를 돕는 비타민D가 함께 들어 있어요"],
  "howto": "하루 4정을 나눠 식후에 드세요(제품 표기 확인). 한 번에 몰아 먹기보다 나눠 먹는 게 좋아요.",
  "cautions": ["신장 결석 병력이 있으면 전문가와 상의하세요",
               "다른 칼슘 제품과 겹쳐 먹지 마세요"],
  "pairs": ["더블엑스", "뉴트리 마린 오메가-3"],
  "target": "뼈 건강이 신경 쓰이는 분, 유제품을 잘 안 먹는 분",
  "tip": "비타민D는 햇빛으로도 채워지니 낮 산책을 같이 하면 좋아요."},
 {"name": "뉴트리 마린 오메가-3", "search": "오메가", "cat": "영양제 · 혈행",
  "alias": ["오메가", "오메가3", "오메가-3", "epa", "dha", "혈행", "눈 건강"],
  "gist": "혈행과 눈 건강 관리에 쓰는 오메가-3 제품이에요.",
  "features": ["120캡슐 30일분 구성", "해양 유래 오메가-3"],
  "howto": "하루 4캡슐을 식후에 나눠 드세요(제품 표기 확인). 비린내가 나면 냉동 보관이 도움이 돼요.",
  "cautions": ["아스피린·항응고제를 드시면 전문가와 상의하세요",
               "수술 전에는 복용을 멈추는 게 좋아요"],
  "pairs": ["더블엑스", "칼맥 디"],
  "target": "기름진 식사를 자주 하는 분, 눈이 자주 뻑뻑한 분",
  "tip": "산화를 막으려면 개봉 후 서늘한 곳에 두세요."},
 {"name": "아세로라 C", "search": "아세로라", "cat": "영양제 · 비타민C",
  "alias": ["아세로라", "비타민c", "비타민 c", "vc"],
  "gist": "천연 비타민C를 챙기는 제품이에요. 환절기 컨디션 관리에 기본으로 많이 드세요.",
  "features": ["300정 100일분 구성", "아세로라 열매 유래"],
  "howto": "하루 3정을 식후에 나눠 드세요(제품 표기 확인).",
  "cautions": ["위가 약하면 공복 복용을 피하세요",
               "요로결석 병력이 있으면 양을 전문가와 상의하세요"],
  "pairs": ["더블엑스", "이뮤니티 에키네시아"],
  "target": "과일·채소 섭취가 적은 분",
  "tip": "비타민C는 물에 녹아서 자주 나눠 먹는 쪽이 좋아요."},
 {"name": "바이탈 팩", "search": "바이탈 팩", "cat": "영양제 · 종합",
  "alias": ["바이탈 팩", "바이탈팩", "에너지 팩"],
  "gist": "하루 필요한 영양을 팩으로 묶은 종합 구성이에요. 여행·출장 때 챙기기 편해요.",
  "features": ["60팩 30일분 구성", "스마트오더로 매달 받을 수 있어요"],
  "howto": "하루 2팩을 나눠 드세요(제품 표기 확인).",
  "cautions": ["다른 종합 영양제와 겹치지 않게 하세요"],
  "pairs": ["뉴트리 마린 오메가-3"],
  "target": "여러 제품을 한 번에 챙기고 싶은 분",
  "tip": "더블엑스와 역할이 겹치니 하나만 고르세요."},
 {"name": "아티스트리", "search": "아티스트리", "cat": "스킨케어",
  "alias": ["아티스트리", "artistry", "스킨케어", "화장품", "크림", "세럼"],
  "gist": "피부 고민별로 라인을 고르는 스킨케어 브랜드예요.",
  "features": ["보습·안티에이징·미스트 등 라인이 나뉘어 있어요",
               "비타민 크림 미스트 같은 데일리 제품도 있어요"],
  "howto": "세안 → 토너 → 세럼 → 크림 순서로, 계절에 따라 보습 단계를 조절하세요.",
  "cautions": ["새 제품은 팔 안쪽에 먼저 테스트하세요",
               "자극이 있으면 바로 중단하세요"],
  "pairs": ["더마아키텍트"],
  "target": "피부 고민에 맞춰 라인을 고르고 싶은 분",
  "tip": "더마아키텍트와 같이 쓰면 홈케어 효과를 받쳐 줘요."},
 {"name": "글리스터", "search": "글리스터", "cat": "구강 케어",
  "alias": ["글리스터", "치약", "칫솔", "구강", "입냄새"],
  "gist": "불소 치약과 칫솔로 구성된 구강 케어 라인이에요.",
  "features": ["프로액션 컴플리트 치약(200g) 등 종류가 있어요",
               "치실·가글과 함께 쓰면 좋아요"],
  "howto": "치약은 pea 크기만 짜서 2분간 닦고, 치실을 하루 한 번 함께 쓰세요.",
  "cautions": ["어린이는 삼키지 않도록 보호자와 함께 쓰세요"],
  "pairs": ["디쉬 드랍스"],
  "target": "온 가족 구강 케어를 챙기는 분",
  "tip": "치약은 소모품이라 스마트오더로 묶어 두면 편해요."},
 {"name": "L.O.C.", "search": "L.O.C", "cat": "홈케어 · 세정제",
  "alias": ["l.o.c", "loc", "다목적 세정제", "세정제", "청소"],
  "gist": "물에 희석해 쓰는 농축 다목적 세정제예요. 한 병으로 오래 써요.",
  "features": ["농축형이라 용도별로 희석해서 사용", "주방·욕실·바닥 등 여러 곳에 써요"],
  "howto": "용도별 희석 비율을 지켜 쓰세요. 희석액은 며칠 안에 쓰는 게 좋아요.",
  "cautions": ["원액을 피부에 오래 묻히지 마세요",
               "식기에는 희석 비율을 낮춰 쓰고 물로 충분히 헹구세요"],
  "pairs": ["디쉬 드랍스"],
  "target": "세제를 자주 사는 게 번거로운 가정",
  "tip": "희석 비율표를 냉장고에 붙여 두면 편해요."},
 {"name": "디쉬 드랍스", "search": "디쉬 드랍스", "cat": "홈케어 · 주방세제",
  "alias": ["디쉬", "디쉬드랍스", "디쉬 드랍스", "주방세제", "설거지"],
  "gist": "소량으로 거품이 잘 나는 농축 주방세제예요.",
  "features": ["1L 대용량", "바이오퀘스트 계열"],
  "howto": "스펀지에 몇 방울만 묻혀 쓰세요. 기름기가 많은 그릇은 따뜻한 물과 함께 쓰면 좋아요.",
  "cautions": ["눈에 들어가지 않게 하세요", "어린이 손이 닿지 않게 보관하세요"],
  "pairs": ["L.O.C."],
  "target": "설거지 양이 많은 가정",
  "tip": "농축이라 한 병이 오래가요 — 코인보다 실속이 좋아요."},
 {"name": "퀸", "search": "퀸", "cat": "홈케어 · 조리기구",
  "alias": ["퀸", "냄비", "프라이팬", "웍", "요리"],
  "gist": "저수분·저유분 요리가 가능한 조리기구 라인이에요.",
  "features": ["스테인리스 다층 구조", "라운지 퀸쿡존에서 레시피 28가지를 볼 수 있어요"],
  "howto": "중불 이하로 예열하고, 물과 기름을 적게 써도 재료 수분으로 익혀요.",
  "cautions": ["빈 냄비를 강불에 오래 두지 마세요",
               "세척 후 물기를 바로 닦아 주세요"],
  "pairs": ["뉴트리 파이토 푸로틴"],
  "target": "건강한 요리를 집에서 하는 분",
  "tip": "퀸쿡존 레시피 28가지가 조합을 알려줘요."},
 # --- 고민·부위별 컨설팅에 쓰는 나머지 제품 ---------------------------------
 #   amway.co.kr '건강고민별'(nutrilite-concerns) 분류와 상품명에서 확인한 규격만 적는다.
 #   원료 함량·섭취 문장은 공식 페이지 본문이 이미지·스크립트로만 있어 확인하지 못했으므로
 #   라벨을 보라는 안내로 둔다(추측 금지). 가격은 늘 실시간 조회로만 말한다.
 {"name": "비젼 헬스", "search": "비젼 헬스", "cat": "영양제 · 눈 건강",
  "alias": ["비젼 헬스", "비젼헬스", "비전 헬스", "비전헬스", "루테인", "눈 영양제"],
  "gist": "눈 건강(눈 노화) 케어로 안내되는 뉴트리라이트 눈 영양제예요.",
  "features": ["30캡슐(30일분) · 90캡슐(90일분) 두 가지",
               "amway.co.kr '눈 건강 > 눈 노화' 분류",
               "'루테인'으로 검색하면 가장 먼저 나오는 제품이에요"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요. 30캡슐이 30일분이라 하루 1캡슐로 채워지는 양이에요.",
  "cautions": ["임신·수유 중이거나 약을 드시면 전문가와 상담하세요",
               "눈이 갑자기 잘 안 보이거나 아프면 안과 진료가 먼저예요"],
  "pairs": ["뉴트리 마린 오메가-3", "아세로라 C"],
  "target": "스마트폰·모니터를 오래 보는 분, 눈이 침침한 분",
  "tip": "눈이 건조하면 오메가-3를 함께 — 두 제품이 채우는 자리가 달라요."},
 {"name": "내 눈에 하트충전 젤리", "search": "하트충전", "cat": "영양제 · 눈 건강(젤리)",
  "alias": ["하트충전", "내 눈에 하트충전", "눈 젤리"],
  "gist": "눈 건강을 젤리로 간식처럼 챙기는 제품이에요.",
  "features": ["60개(30일분) 구성", "n by 뉴트리라이트 라인"],
  "howto": "라벨에 적힌 1일 섭취량을 지켜 드세요. 60개가 30일분이에요.",
  "cautions": ["아이가 삼키지 않도록 보호자와 함께 드세요",
               "임신·수유 중이거나 약을 드시면 전문가와 상담하세요"],
  "pairs": ["비젼 헬스", "카로틴 플러스"],
  "target": "영양제를 잘 못 챙기는 분, 눈 건강을 간식처럼 챙기고 싶은 분",
  "tip": "눈 영양제를 한 번도 못 먹은 날의 대안으로 좋아요."},
 {"name": "비-디에이치에이 블렌드", "search": "비-디에이치에이",
  "cat": "영양제 · 눈·점막",
  "alias": ["비-디에이치에이", "비디에이치에이", "디에이치에이", "dha"],
  "gist": "어두운 곳에서의 시각 적응과 점막 건강으로 안내되는 DHA 중심 제품이에요.",
  "features": ["120캡슐(30일분) 구성", "'눈 건강 > 어두운 곳 시각 적응'·'점막 건강' 분류",
               "'중성지질' 분류에도 함께 안내돼요"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요. 캡슐은 식후에 나눠 드시면 편해요.",
  "cautions": ["아스피린·항응고제를 드시면 전문가와 상의하세요",
               "수술 전에는 복용을 멈추는 게 좋아요"],
  "pairs": ["비젼 헬스", "카로틴 플러스"],
  "target": "밤길·운전이 많거나 눈이 침침한 분",
  "tip": "비젼 헬스와 역할이 조금 달라요 — 하나만 고르셔도 되고, 둘 다면 나눠 드세요."},
 {"name": "카로틴 플러스", "search": "카로틴", "cat": "영양제 · 눈·점막",
  "alias": ["카로틴", "카로틴 플러스", "베타카로틴"],
  "gist": "점막 건강과 어두운 곳 시각 적응으로 안내되는 카로틴 제품이에요.",
  "features": ["90캡슐(30일분) 구성", "'점막 건강'·'어두운 곳 시각 적응' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["임신 중에는 비타민A 계열 과다 섭취를 피해야 하니 전문가와 상의하세요",
               "흡연자는 고용량 베타카로틴을 장기간 먹지 않는 게 좋아요"],
  "pairs": ["비젼 헬스", "비-디에이치에이 블렌드"],
  "target": "눈이 건조하고 점막이 자주 붓는 분",
  "tip": "지용성이라 식후에 드세요."},
 {"name": "지엘에이 블렌드", "search": "지엘에이", "cat": "영양제 · 여성 건강",
  "alias": ["지엘에이", "지엘에이 블렌드", "gla", "감마리놀렌산", "달맞이꽃",
            "달맞이꽃종자유"],
  "gist": "감마리놀렌산(GLA) 중심의 여성 건강 제품이에요.",
  "features": ["120캡슐(30일분) 구성", "'여성 건강 > 월경 전 증후군' 분류",
               "'감마리놀렌산'·'달맞이꽃'으로 검색하면 이 제품이 나와요"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요. 120캡슐이 30일분이에요.",
  "cautions": ["생리통이 심하거나 주기가 크게 흔들리면 산부인과 상담이 먼저예요",
               "임신·수유 중이거나 약을 드시면 전문가와 상의하세요"],
  "pairs": ["아이언 폴릭 플러스", "칼맥 디"],
  "target": "생리 전에 붓기·기분 변화가 큰 분",
  "tip": "2~3주는 꾸준히 먹어 봐야 컨디션 변화를 느끼기 쉬워요."},
 {"name": "루바블렌드", "search": "루바블렌드", "cat": "영양제 · 여성 건강(갱년기)",
  "alias": ["루바블렌드", "루바 블렌드", "루바"],
  "gist": "갱년기 여성 건강으로 안내되는 제품이에요.",
  "features": ["30정(30일분) 구성", "'여성 건강 > 갱년기' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["갱년기 증상이 심하면 산부인과 상담이 먼저예요",
               "임신·수유 중이거나 약을 드시면 전문가와 상의하세요"],
  "pairs": ["칼맥 디", "뉴트리 마린 오메가-3"],
  "target": "갱년기로 컨디션 변화가 큰 분",
  "tip": "칼슘·오메가-3와 같이 보면 뼈·혈행까지 함께 챙길 수 있어요."},
 {"name": "아이언 폴릭 플러스", "search": "아이언 폴릭", "cat": "영양제 · 철분·엽산",
  "alias": ["아이언 폴릭", "아이언폴릭", "철분", "엽산", "철분제"],
  "gist": "철분과 엽산을 함께 챙기는 제품이에요.",
  "features": ["120정(60일분) 구성", "'철분·엽산' 분류",
               "임신 준비·생리 후에 기본으로 많이 찾아요"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요. 120정이 60일분이에요.",
  "cautions": ["위가 불편하면 공복 대신 식사 직후에 드세요",
               "철분제는 변 색을 검게 만들 수 있어요 — 걱정할 변화는 아니에요",
               "임신·수유 중에는 산부인과와 상의하세요"],
  "pairs": ["지엘에이 블렌드", "아세로라 C"],
  "target": "생리량이 많거나 어지럼이 있는 분, 임신을 준비하는 분",
  "tip": "비타민C와 함께 먹으면 철분 흡수가 도움이 돼요."},
 {"name": "비타민 D3+K2", "search": "D3+K2", "cat": "영양제 · 뼈 건강",
  "alias": ["d3+k2", "비타민 d3+k2", "디쓰리"],
  "gist": "비타민D와 K2를 함께 담은 뼈 건강 제품이에요.",
  "features": ["90정(90일분) 구성", "'뼈 건강'·'혈액 응고' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["항응고제(와파린 등)를 드시면 K2는 전문가와 상의하세요",
               "다른 비타민D 제품과 겹쳐 먹지 마세요"],
  "pairs": ["칼맥 디"],
  "target": "실내 생활이 많아 햇빛을 잘 못 보는 분",
  "tip": "칼슘 제품과 역할이 겹치니 하나를 기본으로 정해 두세요."},
 {"name": "칼디", "search": "칼디", "cat": "영양제 · 칼슘",
  "alias": ["칼디"],
  "gist": "칼슘·비타민D 기본 제품이에요.",
  "features": ["75정 구성", "'칼슘/비타민 D/마그네슘' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["신장 결석 병력이 있으면 전문가와 상의하세요"],
  "pairs": ["칼맥 디", "비타민 D3+K2"],
  "target": "칼슘을 간편하게 챙기고 싶은 분",
  "tip": "칼맥 디와 같은 칼슘 계열이니 둘을 함께 드시진 마세요."},
 {"name": "조인트 가드", "search": "조인트 가드", "cat": "영양제 · 관절 건강",
  "alias": ["조인트 가드", "조인트", "글루코사민"],
  "gist": "관절 건강으로 안내되는 제품이에요.",
  "features": ["180정(30일분) 구성", "'뼈 관절 건강 > 관절 건강' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요. 180정이 30일분이에요.",
  "cautions": ["갑자기 붓고 열이 나는 관절은 병원 진료가 먼저예요",
               "갑각류 알레르기가 있으면 성분표를 꼭 확인하세요"],
  "pairs": ["칼맥 디", "뉴트리 마린 오메가-3"],
  "target": "계단·무릎이 시큰한 분, 운동을 오래 해 온 분",
  "tip": "칼슘(뼈)과 관절은 채우는 자리가 달라요 — 같이 보는 게 좋아요."},
 {"name": "코큐텐", "search": "코큐텐", "cat": "영양제 · 혈행·항산화",
  "alias": ["코큐텐", "코엔자임", "코엔자임q10", "q10"],
  "gist": "혈압·항산화 쪽으로 안내되는 코엔자임Q10 제품이에요.",
  "features": ["90캡슐(30일분) 구성", "'혈압'·'항산화'·'콜레스테롤' 분류에 함께 안내"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["혈압약·항응고제를 드시면 전문가와 상의하세요",
               "혈압이 높다는 진단을 받았다면 약을 대신하지 마세요"],
  "pairs": ["뉴트리 마린 오메가-3", "아세로라 C"],
  "target": "혈압·혈행이 신경 쓰이는 분, 나이가 들며 기력이 떨어진 분",
  "tip": "지용성이라 식후에 드세요."},
 {"name": "파워블럭 키토산", "search": "파워블럭", "cat": "영양제 · 콜레스테롤",
  "alias": ["파워블럭", "키토산", "파워블럭 키토산"],
  "gist": "콜레스테롤 관리로 안내되는 키토산 제품이에요.",
  "features": ["180정(30일분) 구성", "'콜레스테롤' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["갑각류 알레르기가 있으면 피하세요",
               "다른 약을 드신다면 2시간 이상 간격을 두세요"],
  "pairs": ["뉴트리 마린 오메가-3"],
  "target": "기름진 식사가 많고 콜레스테롤 수치가 신경 쓰이는 분",
  "tip": "식사할 때 함께 드시는 쪽이 일반적이에요(라벨 확인)."},
 {"name": "화이버 비츠 플러스", "search": "화이버 비츠", "cat": "영양제 · 식이섬유",
  "alias": ["화이버 비츠", "화이버비츠", "화이버"],
  "gist": "식이섬유를 간편하게 채우는 제품이에요.",
  "features": ["408g 구성", "'식이섬유'·'혈당' 분류에 함께 안내"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요. 물을 충분히 함께 드세요.",
  "cautions": ["물을 적게 마시면 오히려 배가 불편할 수 있어요",
               "혈당 관련 약을 드시면 전문가와 상의하세요"],
  "pairs": ["프로바이오틱스", "뉴트리 화이버 파우더"],
  "target": "채소·잡곡이 부족한 분, 배변이 불규칙한 분",
  "tip": "식사 20~30분 전에 드시면 포만감에 도움이 돼요."},
 {"name": "뉴트리 화이버 파우더", "search": "화이버 파우더", "cat": "영양제 · 식이섬유",
  "alias": ["화이버 파우더", "뉴트리 화이버"],
  "gist": "물에 타서 마시는 식이섬유 파우더예요.",
  "features": ["30포(30일분) 구성", "'유산균 식이섬유' 분류"],
  "howto": "1포를 물에 타서 드세요. 물을 충분히 함께 드시는 게 좋아요.",
  "cautions": ["처음엔 양을 줄여 시작하세요", "복부 팽만이 있으면 물 양을 늘려 보세요"],
  "pairs": ["프로바이오틱스", "화이버 비츠 플러스"],
  "target": "배변이 불규칙하고 물 마시는 걸 자주 잊는 분",
  "tip": "아침 공복 한 잔으로 시작하면 습관이 되기 쉬워요."},
 {"name": "비긴", "search": "비긴", "cat": "영양제 · 장 건강",
  "alias": ["비긴"],
  "gist": "온가족 장 건강으로 안내되는 제품이에요.",
  "features": ["30포(30일분) 구성", "'장 건강 > 온가족 장건강' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["처음엔 가스가 찰 수 있어요", "면역이 많이 떨어진 분은 전문가와 상의하세요"],
  "pairs": ["프로바이오틱스", "엔자임 바이옴"],
  "target": "온 가족이 같이 장 건강을 챙기고 싶은 분",
  "tip": "프로바이오틱스와 역할이 겹치니 하나를 기본으로 정하세요."},
 {"name": "엔자임 바이옴", "search": "엔자임", "cat": "영양제 · 효소",
  "alias": ["엔자임", "엔자임 바이옴", "효소"],
  "gist": "소화 효소로 안내되는 제품이에요.",
  "features": ["30포 · 90포 구성", "'효소' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요. 식사 직후가 편해요.",
  "cautions": ["췌장 질환이나 소화기 질환 치료 중이면 전문가와 상의하세요"],
  "pairs": ["프로바이오틱스", "비긴"],
  "target": "먹은 뒤 더부룩하고 소화가 오래 걸리는 분",
  "tip": "유산균과 역할이 달라요 — 장내 환경(유산균) + 소화(효소)."},
 {"name": "징코 엠", "search": "징코", "cat": "영양제 · 혈행·두뇌",
  "alias": ["징코", "징코 엠", "은행잎"],
  "gist": "혈행과 두뇌·기억력으로 안내되는 은행잎 제품이에요.",
  "features": ["60캡슐(30일분) 구성", "'혈행'·'두뇌/기억력' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["항응고제·아스피린을 드시면 전문가와 상의하세요",
               "수술 전에는 복용을 멈추는 게 좋아요"],
  "pairs": ["뉴트리 마린 오메가-3", "코큐텐"],
  "target": "손발이 저리거나 깜빡 잊는 일이 늘어난 분",
  "tip": "오메가-3와 함께 혈행 쪽으로 묶어 챙기는 분이 많아요."},
 {"name": "츄어블 레시틴", "search": "레시틴", "cat": "영양제 · 레시틴",
  "alias": ["레시틴", "츄어블 레시틴"],
  "gist": "레시틴으로 안내되는 제품이에요.",
  "features": ["120정(30일분) 구성", "'레시틴' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 씹어서 드세요.",
  "cautions": ["콩 알레르기가 있으면 성분표를 확인하세요"],
  "pairs": ["징코 엠", "뉴트리 마린 오메가-3"],
  "target": "두뇌·혈행 쪽을 함께 챙기고 싶은 분",
  "tip": "씹어 먹는 제형이라 물 없이도 챙기기 편해요."},
 {"name": "비타민 비 플러스", "search": "비타민 비 플러스", "cat": "영양제 · 비타민B",
  "alias": ["비타민 비 플러스", "비타민b", "비타민 b", "비타민비"],
  "gist": "비타민B를 한 번에 챙기는 제품이에요.",
  "features": ["90정(30일분) 구성", "'비타민 B' 분류", "'피로'·'스트레스' 검색에도 함께 나와요"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 식후에 드세요.",
  "cautions": ["소변이 노랗게 변할 수 있어요 — 비타민B 때문에 생기는 정상적인 변화예요",
               "밤에 먹으면 잠이 설칠 수 있어 낮에 드세요"],
  "pairs": ["더블엑스", "밀크씨슬 이엑스"],
  "target": "야근·피로가 잦은 분, 밥을 거르는 날이 많은 분",
  "tip": "아침 식후에 먹으면 하루 에너지 대사 리듬과 맞아요."},
 {"name": "올데이 비타민 C 플러스", "search": "올데이 비타민 C", "cat": "영양제 · 비타민C",
  "alias": ["올데이", "올데이 비타민c", "올데이 비타민 c"],
  "gist": "하루 종일 나눠 흡수되는 비타민C 제품이에요.",
  "features": ["60정(60일분) · 120정(120일분) 구성", "'비타민 C'·'항산화' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["위가 약하면 공복 복용을 피하세요",
               "요로결석 병력이 있으면 양을 전문가와 상의하세요"],
  "pairs": ["아세로라 C", "더블엑스"],
  "target": "비타민C를 하루 한 번으로 끝내고 싶은 분",
  "tip": "아세로라 C와 역할이 같으니 하나만 고르세요."},
 {"name": "트루 콜라겐", "search": "트루 콜라겐", "cat": "영양제 · 콜라겐",
  "alias": ["트루 콜라겐", "콜라겐"],
  "gist": "피부 탄력으로 안내되는 콜라겐 제품이에요.",
  "features": ["30포 구성", "'콜라겐'·'피부 건강' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요. 포로 나와 간편해요.",
  "cautions": ["어류 유래 성분이 있으면 알레르기를 확인하세요",
               "피부 질환이 있으면 피부과 상담이 먼저예요"],
  "pairs": ["아세로라 C", "트루 세라마이드"],
  "target": "피부 탄력·건조가 신경 쓰이는 분",
  "tip": "비타민C와 함께 챙기면 콜라겐 합성에 도움이 돼요."},
 {"name": "트루 세라마이드", "search": "세라마이드", "cat": "영양제 · 피부 보습",
  "alias": ["세라마이드", "트루 세라마이드"],
  "gist": "피부 보습과 자외선 손상 보호로 안내되는 제품이에요.",
  "features": ["'피부 건강 > 피부 보습·자외선 손상 보호' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["자외선 차단제를 대신하지 않아요 — 겉보습은 따로 챙기세요"],
  "pairs": ["트루 콜라겐", "아티스트리"],
  "target": "피부가 당기고 건조한 분",
  "tip": "겉은 아티스트리 보습, 속은 세라마이드로 나눠 챙기면 좋아요."},
 {"name": "오늘도 눈부시게 글루타치온", "search": "글루타치온", "cat": "영양제 · 항산화",
  "alias": ["글루타치온", "글루타티온", "눈부시게"],
  "gist": "글루타치온으로 안내되는 항산화 제품이에요.",
  "features": ["30매 구성", "'글루타치온' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["임신·수유 중이거나 약을 드시면 전문가와 상의하세요"],
  "pairs": ["아세로라 C", "트루 콜라겐"],
  "target": "피부 톤·광채를 함께 챙기고 싶은 분",
  "tip": "항산화라 아침보다 저녁에 챙기는 분도 많아요(라벨 확인)."},
 {"name": "판토블렌드", "search": "판토블렌드", "cat": "영양제 · 모발·피부",
  "alias": ["판토블렌드", "비오틴"],
  "gist": "비오틴 계열로 모발·피부 쪽에 안내되는 제품이에요.",
  "features": ["60정(30일분) 구성 · 번들팩(90일분)도 있어요",
               "'비오틴'으로 검색하면 이 제품이 나와요"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["탈모가 갑자기 심해지면 피부과 진료가 먼저예요"],
  "pairs": ["트루 콜라겐", "아세로라 C"],
  "target": "모발·손톱이 약해졌다고 느끼는 분",
  "tip": "새티니크 두피 제품과 함께 쓰면 겉과 속을 같이 볼 수 있어요."},
 {"name": "슬림스마트", "search": "슬림스마트", "cat": "영양제 · 체지방 관리",
  "alias": ["슬림스마트", "슬림 스마트"],
  "gist": "체지방 관리로 안내되는 제품이에요.",
  "features": ["180정(30일분) 구성", "'체지방 관리' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["카페인에 예민하면 저녁 복용을 피하세요",
               "식사 조절·운동을 대신하지 않아요"],
  "pairs": ["씨엘에이", "화이버 비츠 플러스"],
  "target": "운동을 시작했는데 체지방이 잘 안 빠지는 분",
  "tip": "운동 30분 전에 챙기는 분이 많아요(라벨 확인)."},
 {"name": "씨엘에이", "search": "씨엘에이", "cat": "영양제 · 체지방 관리",
  "alias": ["씨엘에이", "cla"],
  "gist": "체지방 관리로 안내되는 CLA 제품이에요.",
  "features": ["180캡슐(30일분) 구성", "'체지방 관리' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["지용성이라 식후에 드세요", "체중 감량을 대신하지 않아요"],
  "pairs": ["슬림스마트", "바디키 식사대용 쉐이크"],
  "target": "체지방 관리와 함께 근육을 지키고 싶은 분",
  "tip": "단백질 섭취를 같이 늘리면 더 균형 있게 볼 수 있어요."},
 {"name": "스키니버닝 상큼자몽 시네트롤", "search": "스키니버닝",
  "cat": "영양제 · 체지방 관리",
  "alias": ["스키니버닝", "시네트롤"],
  "gist": "체지방 관리로 안내되는 포 형태 제품이에요.",
  "features": ["14포(14일분) 구성", "'체지방 관리' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["자몽 성분이 있어 약을 드시면 전문가와 상의하세요"],
  "pairs": ["슬림스마트", "씨엘에이"],
  "target": "체지방 관리 제품을 처음 시작하는 분",
  "tip": "14일분이라 먼저 짧게 써 보고 맞는지 보기 좋아요."},
 {"name": "슬림 팩", "search": "슬림 팩", "cat": "영양제 · 다이어트 구성",
  "alias": ["슬림 팩", "슬림팩"],
  "gist": "체지방·식이섬유·단백질을 한 팩으로 묶은 다이어트 구성이에요.",
  "features": ["60포(30일분) 구성", "'체지방 관리'·'건강 맞춤 솔루션' 분류",
               "스마트오더 프로그램으로도 받을 수 있어요"],
  "howto": "제품 라벨에 적힌 순서대로 하루 2포를 나눠 드세요.",
  "cautions": ["한 끼를 영양제로 대신하지 마세요 — 식사는 따로 챙기세요",
               "임신·수유 중이거나 약을 드시면 전문가와 상의하세요"],
  "pairs": ["바디키 식사대용 쉐이크", "프로바이오틱스"],
  "target": "여러 제품을 매일 챙기기 번거로운 분",
  "tip": "따로 사는 것보다 팩 구성이 편해요 — 대신 내용은 라벨로 확인하세요."},
 {"name": "바디키 식사대용 쉐이크", "search": "바디키", "cat": "식품 · 체중조절용",
  "alias": ["바디키", "식사대용", "칼로리바"],
  "gist": "한 끼를 대신하는 체중조절용 쉐이크예요.",
  "features": ["그레인·카페라떼·초콜릿·밀크티 네 가지 맛, 14포 구성",
               "칼로리바(14개)도 같은 라인이에요", "'체중조절용 조제식품' 분류"],
  "howto": "1포를 물에 타서 한 끼 대용으로 드세요. 하루 한 끼 정도가 무리 없어요.",
  "cautions": ["두 끼 이상 대신하면 영양이 부족해질 수 있어요",
               "임신·수유 중이거나 질환이 있으면 전문가와 상의하세요"],
  "pairs": ["슬림 팩", "화이버 비츠 플러스"],
  "target": "아침을 거르거나 점심을 간단히 때우는 분",
  "tip": "과일·견과를 곁들이면 한 끼로 든든해요."},
 {"name": "카보 저스트", "search": "카보 저스트", "cat": "영양제 · 식이섬유",
  "alias": ["카보 저스트", "카보저스트"],
  "gist": "식사 전 탄수화물 부담을 줄이는 식이섬유 제품이에요.",
  "features": ["120정(10일분) 구성", "'식이섬유' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 식사 전에 드세요.",
  "cautions": ["물을 충분히 마시세요", "혈당 약을 드시면 전문가와 상의하세요"],
  "pairs": ["화이버 비츠 플러스", "슬림스마트"],
  "target": "외식·면류가 잦은 분",
  "tip": "10일분이라 시험해 보기 좋은 구성이에요."},
 {"name": "뉴트리키즈 비타민 무기질", "search": "뉴트리키즈 비타민",
  "cat": "영양제 · 어린이",
  "alias": ["뉴트리키즈 비타민", "키즈 비타민", "뉴트리키즈"],
  "gist": "어린이 기본 비타민·무기질 제품이에요.",
  "features": ["120정(30일분) 구성", "'어린이'·'종합비타민' 분류"],
  "howto": "제품 라벨에 적힌 연령별 양을 지켜 주세요. 보호자가 함께 챙겨 주세요.",
  "cautions": ["어린이가 함부로 꺼내 먹지 않게 보관하세요",
               "질환이 있거나 약을 먹으면 전문가와 상의하세요"],
  "pairs": ["뉴트리키즈 이뮤니티 플러스", "뉴트리키즈 오메가-3 젤리"],
  "target": "밥을 잘 안 먹는 아이, 편식이 심한 아이",
  "tip": "아이 양은 라벨 기준을 넘기지 마세요."},
 {"name": "뉴트리키즈 오메가-3 젤리", "search": "뉴트리키즈 오메가",
  "cat": "영양제 · 어린이",
  "alias": ["키즈 오메가", "뉴트리키즈 오메가", "오메가-3 젤리"],
  "gist": "아이용 오메가-3 젤리예요.",
  "features": ["72개(12일분) 구성", "'어린이'·'혈행' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 주세요. 씹어 먹는 젤리예요.",
  "cautions": ["삼키지 않도록 보호자가 지켜봐 주세요",
               "어린이가 함부로 꺼내 먹지 않게 보관하세요"],
  "pairs": ["뉴트리키즈 비타민 무기질"],
  "target": "생선을 잘 안 먹는 아이",
  "tip": "12일분이라 아이가 잘 먹는지 먼저 확인하기 좋아요."},
 {"name": "뉴트리키즈 이뮤니티 플러스", "search": "뉴트리키즈 이뮤니티",
  "cat": "영양제 · 어린이",
  "alias": ["키즈 이뮤니티", "뉴트리키즈 이뮤니티"],
  "gist": "아이 면역을 위한 포 형태 제품이에요.",
  "features": ["30포(30일분) 구성", "'어린이' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 주세요.",
  "cautions": ["처음엔 반 포부터 시작해 보세요", "아이가 아프면 소아과 진료가 먼저예요"],
  "pairs": ["뉴트리키즈 비타민 무기질", "프로바이오틱스"],
  "target": "환절기마다 아이가 자주 아픈 집",
  "tip": "어린이 유산균 전용 제품은 없어서, 필요하면 소아과·약사와 상의하세요."},
 {"name": "뉴트리키즈 푸로틴 베리", "search": "뉴트리키즈 푸로틴", "cat": "영양제 · 어린이 단백질",
  "alias": ["키즈 푸로틴", "뉴트리키즈 푸로틴"],
  "gist": "아이용 단백질 쉐이크예요.",
  "features": ["500g 구성", "'어린이'·'단백질/아미노산' 분류"],
  "howto": "제품 라벨에 적힌 양을 물이나 우유에 타서 주세요.",
  "cautions": ["우유 알레르기가 있으면 성분표를 확인하세요"],
  "pairs": ["뉴트리키즈 비타민 무기질"],
  "target": "아이가 고기·생선을 잘 안 먹는 집",
  "tip": "간식 대신 한 잔으로 바꾸면 든든해요."},
 {"name": "굿 슬립 밸런스", "search": "굿 슬립", "cat": "영양제 · 수면 건강",
  "alias": ["굿 슬립", "굿슬립", "슬립 밸런스", "수면 영양제"],
  "gist": "수면 건강으로 안내되는 제품이에요.",
  "features": ["90정(30일분) · 270정(90일분) 구성", "'수면 건강' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 잠들기 전에 드세요.",
  "cautions": ["코골이·수면무호흡이 의심되면 병원 검사가 먼저예요",
               "졸림이 남으면 운전을 피하세요"],
  "pairs": ["마그네슘+릴랙스", "칼맥 디"],
  "target": "잠드는 데 오래 걸리거나 자다 깨는 분",
  "tip": "자기 30분 전 화면을 끄는 것과 같이 하면 체감이 커요."},
 {"name": "마그네슘+릴랙스", "search": "마그네슘", "cat": "영양제 · 스트레스",
  "alias": ["마그네슘+릴랙스", "마그네슘 릴랙스", "릴랙스"],
  "gist": "스트레스로 인한 긴장 완화로 안내되는 마그네슘 제품이에요.",
  "features": ["30포(30일분) 구성", "'스트레스 관리 > 스트레스로 인한 긴장 완화' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요. 저녁이 편해요.",
  "cautions": ["신장 질환이 있으면 전문가와 상의하세요", "설사가 나면 양을 줄이세요"],
  "pairs": ["굿 슬립 밸런스", "비타민 비 플러스"],
  "target": "긴장이 잘 안 풀리고 어깨가 뭉치는 분",
  "tip": "칼맥 디와 함께라면 마그네슘이 겹치니 하나를 선택하세요."},
 {"name": "앨로케어", "search": "앨로케어", "cat": "영양제 · 코 건강",
  "alias": ["앨로케어", "알로에", "코 건강"],
  "gist": "코 건강으로 안내되는 제품이에요.",
  "features": ["180정(30일분) 구성", "'코 건강' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["코막힘이 오래가거나 피가 나면 이비인후과 진료가 먼저예요"],
  "pairs": ["이뮤니티 에키네시아", "아세로라 C"],
  "target": "환절기만 되면 코가 막히고 재채기가 나는 분",
  "tip": "알레르기 비염은 영양제보다 진료·환경 관리가 먼저예요."},
 {"name": "면역 톡! 비타민D", "search": "면역 톡", "cat": "영양제 · 비타민D",
  "alias": ["면역 톡", "면역톡", "비타민d", "비타민 d"],
  "gist": "비타민D를 간편하게 챙기는 제품이에요.",
  "features": ["60캡슐(60일분) 구성", "'칼슘/비타민 D'·'면역' 검색에 함께 나와요"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 식후에 드세요.",
  "cautions": ["다른 비타민D 제품과 겹쳐 먹지 마세요"],
  "pairs": ["이뮤니티 에키네시아", "칼맥 디"],
  "target": "실내 생활이 많고 겨울에 컨디션이 떨어지는 분",
  "tip": "점심 산책 15분을 같이 하면 더 좋아요."},
 {"name": "내 몸에 풀 파워 면역젤리", "search": "면역젤리", "cat": "영양제 · 면역(젤리)",
  "alias": ["면역젤리", "풀 파워 면역"],
  "gist": "면역을 젤리로 간식처럼 챙기는 제품이에요.",
  "features": ["14포(14일분) 구성", "'장 건강 > 면역'·'건강 간식' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요.",
  "cautions": ["아이가 먹을 때는 보호자와 함께 드세요"],
  "pairs": ["이뮤니티 에키네시아", "프로바이오틱스"],
  "target": "영양제를 잘 못 챙기는 분, 가족이 같이 챙기고 싶은 집",
  "tip": "14일분이라 먼저 짧게 써 보기 좋아요."},
 {"name": "머슬파워 부스터", "search": "머슬파워", "cat": "영양제 · 근력",
  "alias": ["머슬파워", "부스터"],
  "gist": "근력으로 안내되는 포 형태 제품이에요.",
  "features": ["14포(14일분) 구성", "'관절 건강 > 근력' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 지켜 드세요. 운동하는 날이 편해요.",
  "cautions": ["운동을 대신하지 않아요", "질환이 있으면 전문가와 상의하세요"],
  "pairs": ["뉴트리 파이토 푸로틴", "조인트 가드"],
  "target": "근력이 줄었다고 느끼는 분, 운동을 시작한 분",
  "tip": "단백질과 함께 챙기면 근력 관리에 균형이 잡혀요."},
 {"name": "오메가-3 밸런스", "search": "오메가-3 밸런스", "cat": "영양제 · 혈행",
  "alias": ["오메가-3 밸런스", "오메가3 밸런스"],
  "gist": "오메가-3를 90일분으로 넉넉히 챙기는 제품이에요.",
  "features": ["360캡슐(90일분) 구성", "'혈행'·'중성지질'·'건조한 눈' 분류"],
  "howto": "제품 라벨에 적힌 1일 섭취량을 식후에 나눠 드세요.",
  "cautions": ["항응고제를 드시면 전문가와 상의하세요", "수술 전에는 복용을 멈추세요"],
  "pairs": ["비젼 헬스", "코큐텐"],
  "target": "오메가-3를 오래 챙길 분",
  "tip": "뉴트리 마린 오메가-3와 같은 계열이니 하나만 드세요."},
]

# 제품이 특정되지 않을 때 쓰는 주제별 안내 (위에서부터 먼저 맞는 것을 쓴다)
_ASK_TOPICS = [
 # 라운지 안 기능 — AI 상담소에서 앱 사용법을 물을 때도 여기서 답한다.
 (("옷장", "코인", "도장", "10코어", "십코어", "피드", "사진찍기", "사진 찍기",
   "소원", "약속", "라운지"),
  "이 라운지 안 기능이에요. 🛍️ 옷장은 오른쪽 위 ‘☰ 더보기 → 🛍️ 옷장’에서 열고, "
  "코인은 도장 1개마다 🪙+1 씩 쌓여요. 📋 10코어 판은 왼쪽 위 도장판이나 ‘더보기 → "
  "📋 10코어 판’에서 열고, 도장은 항목을 누르면 직접 찍혀요(타이머 존은 자동). "
  "어느 화면을 어떻게 여는지 물어봐 주시면 그 자리까지 자세히 알려드릴게요."),
 (("건조", "습도", "건조해", "건조함", "공기가 나빠", "미세먼지"),
  "방이 건조하면 옵티미스트 가습기(워셔블 필터·필터는 씻어서 사용, 습도 40~60%가 적당)를, "
  "미세먼지·냄새가 고민이면 엣모스피어 스카이 공기청정기를 먼저 살펴보세요. "
  "어느 방에 쓸지(침실·거실·아이방)와 넓이를 알려주시면 더 좁혀 드릴게요. "
  "피부가 건조한 것이라면 아티스트리·더마아키텍트 쪽이에요."),
 (("가격", "얼마", "비싸", "pv", "bv", "얼마예요", "가격표"),
  "가격·PV/BV는 공식 사이트와 주문 화면에서 확인하는 게 정확해요. "
  "제가 방금 amway.co.kr에서 조회한 값이 있으면 함께 보여드릴게요. "
  "PV/BV는 ABO 등급·프로모션에 따라 달라질 수 있어 주문 직전 한 번 더 확인하세요."),
 (("처음", "입문", "시작", "뭐부터", "기본"),
  "처음이면 (1) 매일 마시는 물 — 이스프링, (2) 기본 영양 — 더블엑스, "
  "(3) 아침 한 잔 — 뉴트리 파이토 푸로틴 순서가 무리가 없어요. "
  "한 번에 다 사기보다 하나씩 2~4주 써 보고 늘리는 편이 좋아요."),
 (("추천", "뭐가 좋", "골라", "선택"),
  "고민을 알려주시면 딱 맞는 걸로 좁혀 드릴게요. "
  "물·공기 같은 생활 제품인지, 영양제인지, 피부·홈케어인지 먼저 말씀해 주세요."),
 (("배송", "주문", "스마트오더", "반품", "교환"),
  "주문·배송·반품은 amway.co.kr 주문 내역에서 처리하고, 급하면 고객센터(1588-0080)로 "
  "문의하시면 빨라요. 스마트오더는 매달 같은 날 자동 배송이라 리필 제품이 저렴해요."),
 (("부작용", "주의", "먹어도", "임산부", "수유", "아이", "어린이"),
  "영양제는 정해진 양을 지키는 게 가장 중요해요. 임신·수유 중이거나 약을 드시는 분, "
  "아이에게 줄 때는 먼저 의사·약사와 상의하세요. "
  "이상 반응이 있으면 바로 중단하고 상담하세요."),
]

# --- 건강 고민·부위·목적별 컨설팅 (제품 이름 없이 물어도 답한다) -----------------
#   amway.co.kr '건강고민별'(/category/nutrilite/nutrilite-concerns/c/nutrilite-concerns-*)의
#   분류 이름과 그 분류에 실제로 걸려 있는 제품만 적었다(2026-12-12 확인).
#   가격은 적지 않는다 — 늘 실시간 조회로만 말한다. "치료·완치·예방" 표현도 쓰지 않는다.
#   picks: (제품명, 맡는 자리, 한 줄 설명) / more: 더 얹을 수 있는 것
_ASK_CONSULT = [
 {"key": "eye", "title": "눈 건강",
  "keys": ("눈이", "눈에", "눈 건강", "눈 영양제", "눈이 침침", "눈이 건조", "눈 건조",
            "안구", "안구건조", "시력", "루테인", "눈이 뻑뻑", "눈 피로", "안과"),
  "head": "눈은 한 번 나빠지면 되돌리기 어려워서 매일 조금씩 채우는 쪽이 좋아요. "
          "스마트폰을 오래 보는 날엔 특히요.",
  "picks": [
   ("비젼 헬스", "눈 노화·침침함",
    "amway.co.kr '눈 건강 > 눈 노화'로 안내되는 눈 영양제예요. 30캡슐(30일분)·90캡슐(90일분) 두 가지예요."),
   ("뉴트리 마린 오메가-3", "눈이 건조하고 뻑뻑할 때",
    "'눈 건강 > 건조한 눈'으로도 안내되는 오메가-3예요. 하루 4캡슐을 식후에 나눠 드세요."),
   ("아세로라 C", "항산화 기본",
    "비타민C로 눈의 산화 부담을 받쳐 주는 자리예요. 하루 3정을 식후에 나눠 드세요.")],
  "why": "눈 노화(비젼 헬스) · 건조(오메가-3) · 항산화(비타민C)로 서로 다른 자리를 채우는 "
         "3단 구성이에요. 같은 눈 영양제를 두 개 겹쳐 드시는 건 피하세요.",
  "order": "세 제품 모두 식후에 드시면 잊지 않고 챙기기 쉬워요. 한 번에 다 시작하지 말고 "
           "1~2주 간격으로 하나씩 늘려 보세요.",
  "caution": "눈이 갑자기 잘 안 보이거나 아프고 빛이 번져 보이면 영양제보다 안과 진료가 "
             "먼저예요. 임신·수유 중이거나 약을 드시면 전문가와 상의하세요.",
  "next": "스마트폰을 하루 몇 시간 보는지, 렌즈를 오래 끼는지 알려주시면 그에 맞춰 "
          "양을 조절해 드릴게요.",
  "more": ["비-디에이치에이 블렌드 (어두운 곳이 잘 안 보일 때)",
           "카로틴 플러스 (점막·눈 건강)", "내 눈에 하트충전 젤리 (젤리로 간식처럼)",
           "더블엑스 (기본 종합)"]},
 {"key": "woman", "title": "자궁·여성 건강",
  "keys": ("자궁", "여성", "여성 영양", "여성한테", "생리", "생리통", "생리 전", "생리전", "월경",
            "pms", "생리불순", "생리 불순"),
  "head": "자궁 자체만을 위한 영양제는 amway.co.kr 건강고민별 분류에도 따로 없어요. "
          "대신 여성 건강은 ① 월경 전 컨디션 ② 철분 ③ 칼슘·뼈 세 갈래로 나눠 챙기는 게 실용적이에요.",
  "picks": [
   ("지엘에이 블렌드", "월경 전 컨디션(PMS)",
    "감마리놀렌산(GLA) 중심 제품이에요. '여성 건강 > 월경 전 증후군' 분류예요. 120캡슐 30일분."),
   ("아이언 폴릭 플러스", "철분·엽산",
    "생리로 철분이 빠지기 쉬운 분께 기본이에요. 120정 60일분 구성이에요."),
   ("칼맥 디", "칼슘·마그네슘·비타민D",
    "여성은 뼈 관리도 같이 보게 돼서 칼슘 자리를 함께 채우는 걸 권해요. 120정 30일분.")],
  "why": "월경 전 컨디션(GLA) · 철분 · 칼슘까지, 여성 건강에서 자주 비는 세 자리를 "
         "나눠 채우는 구성이에요.",
  "order": "지엘에이 블렌드는 2~3주는 꾸준히 먹어 봐야 컨디션 변화를 느끼기 쉬워요. "
           "철분은 위가 불편하면 식사 직후에 드세요.",
  "caution": "생리통이 심하거나 주기가 크게 흔들리면 영양제보다 산부인과 진료가 먼저예요. "
             "자궁·난소 질환이 의심되면 검사가 우선이에요.",
  "next": "생리 전에 뭐가 제일 힘든지(붓기·통증·기분) 알려주시면 그쪽으로 더 좁혀 드릴게요.",
  "more": ["루바블렌드 (갱년기)", "뉴트리 마린 오메가-3 (혈행·손발 냉증)",
           "더블엑스 (기본 종합)", "프로바이오틱스 (장·면역)"]},
 {"key": "pregnancy", "title": "임신 준비·수유",
  "keys": ("임신", "임신 준비", "임신준비", "수유", "태아", "출산", "산모", "임산부"),
  "head": "임신 준비·임신 중에는 '무엇을 더 먹을까'보다 '먼저 확인하는 것'이 중요해요. "
          "드시는 양은 산부인과에서 확인받으시고, 아래는 보통 기본으로 챙기는 자리예요.",
  "picks": [
   ("아이언 폴릭 플러스", "엽산·철분",
    "엽산·철분은 임신 준비 때 가장 먼저 챙기는 기본이에요. 120정 60일분."),
   ("칼맥 디", "칼슘·비타민D", "임신 중에는 칼슘 자리도 함께 봐요. 120정 30일분."),
   ("뉴트리 마린 오메가-3", "오메가-3",
    "혈행·눈 건강으로 안내되는 오메가-3예요. 드시기 전 산부인과에 한 번 확인하세요.")],
  "why": "엽산 → 칼슘 → 오메가-3 순서로 기본을 채우는 구성이에요.",
  "order": "엽산은 임신 전부터 꾸준히가 기본이에요. 철분은 공복에 속이 쓰리면 식후로 옮기세요.",
  "caution": "임신·수유 중에는 영양제도 산부인과·약사와 먼저 상의하세요. 오메가-3는 "
             "출산 전 중단 시기를 안내받는 경우가 있어요.",
  "next": "임신 준비 중인지, 몇 주째인지 알려주시면 그 시기에 맞는 것만 추려 드릴게요.",
  "more": ["더블엑스 (기본 종합 — 임신용 제품은 아니에요)", "프로바이오틱스 (장 건강)"]},
 {"key": "menopause", "title": "갱년기 관리",
  "keys": ("갱년기", "폐경", "홍조", "식은땀"),
  "head": "갱년기는 호르몬 변화로 잠·기분·체온이 같이 흔들리는 시기예요. 영양은 "
          "갱년기 제품 · 뼈 · 혈행 세 자리로 받치면 좋아요.",
  "picks": [
   ("루바블렌드", "갱년기 여성 건강", "amway.co.kr '여성 건강 > 갱년기' 분류예요. 30정 30일분."),
   ("칼맥 디", "칼슘·비타민D", "호르몬 변화 때 뼈 관리도 같이 보게 돼요. 120정 30일분."),
   ("뉴트리 마린 오메가-3", "혈행", "손발 냉증·혈행이 같이 신경 쓰일 때요. 120캡슐 30일분.")],
  "why": "갱년기(루바블렌드) · 뼈(칼맥) · 혈행(오메가-3)으로 이 시기에 자주 비는 세 자리를 "
         "나눠 채우는 구성이에요.",
  "order": "식후에 나눠 드세요. 증상이 심한 시기에는 산부인과 상담을 같이 받는 게 좋아요.",
  "caution": "홍조·불면·기분 저하가 일상생활을 힘들게 하면 영양제보다 산부인과 상담이 "
             "먼저예요. 임신·수유 중이거나 약을 드시면 전문가와 상의하세요.",
  "next": "잠·기분·뼈 중 어느 쪽이 제일 불편한지 알려주시면 거기에 맞춰 드릴게요.",
  "more": ["굿 슬립 밸런스 (수면)", "지엘에이 블렌드", "비타민 비 플러스", "더블엑스"]},
 {"key": "liver", "title": "간 건강·숙취",
  "keys": ("간 건강", "간에 좋", "간이 안", "간을", "숙취", "음주", "회식", "술자리",
            "술 마시", "술 마시", "해장"),
  "head": "간은 술·야근·기름진 식사가 겹치는 시기에 특히 신경 쓰이죠. 술을 줄이는 게 "
          "먼저이고, 영양은 간 건강 · 에너지 대사 · 기본 영양 세 자리로 받치면 좋아요.",
  "picks": [
   ("밀크씨슬 이엑스", "간 건강", "amway.co.kr '간 건강' 분류예요. 60정 30일분."),
   ("비타민 비 플러스", "에너지 대사", "술자리·야근 다음날 기력 자리를 받쳐요. 90정 30일분."),
   ("더블엑스", "기본 종합 영양", "간 건강 제품만 먹고 기본 영양을 빠뜨리는 경우가 많아요.")],
  "why": "간(밀크씨슬) · 에너지 대사(비타민B) · 기본(더블엑스)으로 술자리 뒤에 비는 자리를 "
         "나눠 채우는 구성이에요. 영양제가 술을 대신하지는 않아요.",
  "order": "밀크씨슬은 매일 같은 시간(저녁 식후), 비타민B는 낮 식후에 드세요. "
           "술 마시는 날만 몰아 먹기보다 매일이 좋아요.",
  "caution": "간 수치가 높다는 진단을 받았거나 눈·피부가 노래지면 병원 검사가 먼저예요. "
             "음주는 줄이는 게 기본이에요.",
  "next": "술자리가 얼마나 잦은지 알려주시면 양과 조합을 조절해 드릴 수 있어요.",
  "more": ["아세로라 C (항산화)", "코큐텐", "뉴트리 파이토 푸로틴 (아침 대용)"]},
 {"key": "fatigue", "title": "피로·기력",
  "keys": ("피로", "피곤", "기력", "지치", "무기력", "야근", "에너지", "졸리",
            "힘이 없", "축 처"),
  "head": "피로는 영양 하나로 해결되지 않아요. 잠·물·식사가 바탕이고, 그 위에 "
          "'기본 영양 + 에너지 대사 + 간' 세 자리를 얹으면 체감이 빨라요.",
  "picks": [
   ("더블엑스", "기본 종합 영양",
    "비타민·미네랄·식물영양소를 한 번에 챙기는 기본이에요. 하루 1회 팩마다 1정씩 식후에."),
   ("비타민 비 플러스", "에너지 대사",
    "비타민B는 밥을 에너지로 바꾸는 자리를 도와요. 90정 30일분."),
   ("밀크씨슬 이엑스", "간 건강", "술자리·야근이 잦으면 간 자리를 같이 봐요. 60정 30일분.")],
  "why": "기본(더블엑스) · 에너지 대사(비타민B) · 간(밀크씨슬)로 피로가 쌓이는 세 자리를 "
         "나눠 채우는 구성이에요.",
  "order": "아침 식후에 더블엑스와 비타민B, 저녁 식후에 밀크씨슬이 무난해요. "
           "비타민B는 밤에 먹으면 잠이 설칠 수 있어요.",
  "caution": "6개월 넘게 피로가 이어지거나 체중이 줄고 열이 나면 영양제보다 검진이 먼저예요.",
  "next": "잠은 몇 시간 자는지, 술자리가 얼마나 잦은지 알려주시면 우선순위를 정해 드릴게요.",
  "more": ["뉴트리 파이토 푸로틴 (아침 대용)", "아세로라 C (항산화)",
           "코큐텐 (혈압·항산화)", "더블엑스 10 데이즈 (바쁜 날 간편하게)"]},
 {"key": "immune", "title": "면역·환절기",
  "keys": ("면역", "감기", "환절기", "콧물", "기침", "칼칼", "목이 아", "백신"),
  "head": "환절기 면역은 '면역 제품 하나'보다 장 · 비타민D · 항산화를 같이 보는 쪽이 "
          "안정적이에요.",
  "picks": [
   ("이뮤니티 에키네시아", "면역 기능",
    "amway.co.kr '건강고민별 > 면역 기능 증진' 분류예요. 14포(14일분)·56포(56일분)."),
   ("아세로라 C", "항산화 비타민C",
    "환절기 기본으로 가장 많이 드는 제품이에요. 300정 100일분 구성이에요."),
   ("프로바이오틱스", "장 면역",
    "면역의 상당 부분이 장에서 시작돼요. 30포 30일분.")],
  "why": "면역(에키네시아) · 항산화(비타민C) · 장(유산균)으로 세 방향에서 받치는 구성이에요. "
         "에키네시아는 짧게 집중해서 쓰는 편이에요.",
  "order": "에키네시아는 컨디션이 흔들리는 2~4주에 집중, 나머지는 매일 꾸준히가 기본이에요.",
  "caution": "국화과 알레르기가 있으면 에키네시아는 피하세요. 면역 억제제를 드시면 "
             "전문가와 상의하세요.",
  "next": "환절기에 주로 어떤 증상이 오는지 알려주시면 코·목 쪽까지 맞춰 드릴게요.",
  "more": ["면역 톡! 비타민D", "밸런스 위드인 이뮤니티", "내 몸에 풀 파워 면역젤리",
           "더블엑스"]},
 {"key": "gut", "title": "장 건강·소화",
  "keys": ("장이", "장에", "장 건강", "장 트러블", "장트러블", "변비", "설사", "소화가",
            "소화 안", "소화", "더부룩", "가스가", "배변", "유산균", "장내", "속이 안 좋"),
  "head": "장은 '유산균 하나'보다 ① 유산균 ② 식이섬유 ③ 소화 효소 세 자리를 같이 볼 때 "
          "편해져요.",
  "picks": [
   ("프로바이오틱스", "유산균",
    "장 건강 기본 제품이에요. 30포(30일분)·90포 구성이에요."),
   ("화이버 비츠 플러스", "식이섬유",
    "'식이섬유'와 '혈당' 분류에 함께 안내되는 식이섬유 제품이에요. 408g."),
   ("엔자임 바이옴", "소화 효소",
    "먹은 뒤 더부룩할 때 효소 자리를 채워요. 30포·90포 구성.")],
  "why": "유산균(장내 환경) · 식이섬유(배변·포만감) · 효소(소화)로 장의 서로 다른 일을 "
         "나눠 돕는 구성이에요.",
  "order": "유산균은 아침 공복이나 식후, 식이섬유는 물을 충분히 함께, 효소는 식사 직후가 편해요.",
  "caution": "피가 섞인 변, 2주 넘는 변비·설사, 체중 감소가 있으면 병원 검사가 먼저예요. "
             "위 건강은 공식 분류에 전용 제품이 없어 소화 쪽으로 안내해요.",
  "next": "변비인지 더부룩함인지, 하루 물을 얼마나 마시는지 알려주시면 조합을 바꿔 드릴게요.",
  "more": ["비긴 (온가족 장건강)", "뉴트리 화이버 파우더", "카보 저스트",
           "밸런스 위드인 (이뮤니티·슬림핏·더블유)"]},
 {"key": "bone", "title": "뼈·관절",
  "keys": ("뼈", "관절", "무릎", "골밀도", "칼슘", "연골", "어깨가", "허리가",
            "손목이", "디스크"),
  "head": "뼈·관절은 ① 칼슘·비타민D ② 관절 ③ 근력 세 갈래로 나눠서 봐요. "
          "무릎이 시큰할 때 칼슘만으로는 부족해요.",
  "picks": [
   ("칼맥 디", "칼슘·마그네슘·비타민D", "'뼈 건강' 분류예요. 120정 30일분·360정 90일분."),
   ("조인트 가드", "관절 건강", "'관절 건강' 분류예요. 180정 30일분."),
   ("뉴트리 마린 오메가-3", "혈행·관절 주변",
    "기름진 식사가 많으면 함께 챙기는 분이 많아요. 120캡슐 30일분.")],
  "why": "뼈(칼슘·D) · 관절(조인트 가드) · 혈행(오메가-3)으로 채우는 자리가 서로 달라요.",
  "order": "칼슘은 나눠서 식후에, 조인트 가드는 라벨 양을 지켜 드세요. 한 번에 몰아 먹지 마세요.",
  "caution": "갑자기 붓고 열이 나는 관절, 다친 뒤 아픈 관절은 병원 진료가 먼저예요. "
             "신장 결석 병력이 있으면 칼슘 양을 전문가와 상의하세요.",
  "next": "계단·쪄그려기 등 어떤 동작이 힘든지 알려주시면 더 좁혀 드릴게요.",
  "more": ["비타민 D3+K2", "칼디", "머슬파워 부스터 (근력)", "더블엑스"]},
 {"key": "blood", "title": "혈행·콜레스테롤",
  "keys": ("혈행", "혈액순환", "콜레스테롤", "중성지방", "중성지질", "혈압", "혈당",
            "혈관", "손발 저림", "손발이 차", "손이 차", "발이 차", "수족냉증", "냉증",
            "저림", "고지혈", "기름진 식사"),
  "head": "혈행은 '오메가-3 하나'보다 ① 혈행 ② 항산화 ③ 식이섬유를 같이 보는 쪽이 "
          "좋아요. 수치가 높다는 진단을 받았다면 약을 대신하지 마세요.",
  "picks": [
   ("뉴트리 마린 오메가-3", "혈행·중성지질", "'혈행'·'중성지질' 분류예요. 120캡슐 30일분."),
   ("코큐텐", "혈압·항산화", "'혈압'과 '항산화' 분류에 함께 안내돼요. 90캡슐 30일분."),
   ("파워블럭 키토산", "콜레스테롤", "'콜레스테롤' 분류예요. 180정 30일분.")],
  "why": "혈행(오메가-3) · 항산화(코큐텐) · 콜레스테롤(키토산)로 서로 다른 지점을 보는 "
         "구성이에요. 갑각류 알레르기가 있으면 키토산은 빼세요.",
  "order": "세 제품 모두 식후에 드세요. 키토산은 다른 약과 2시간 이상 간격을 두세요.",
  "caution": "혈압·콜레스테롤 약을 드시면 영양제를 더하기 전에 전문가와 상의하세요. "
             "가슴 통증·저림이 갑자기 생기면 바로 진료받으세요.",
  "next": "검진 수치(콜레스테롤·중성지방·혈압)를 알려주시면 우선순위를 정해 드릴게요.",
  "more": ["징코 엠 (손발 저림)", "비-디에이치에이 블렌드", "화이버 비츠 플러스 (혈당)",
           "츄어블 레시틴"]},
 {"key": "skin", "title": "피부·모발",
  "keys": ("피부", "모발", "머리카락", "탈모", "두피", "콜라겐", "탄력", "주름",
            "이너뷰티", "비오틴", "손톱", "피부가 건조"),
  "head": "피부·모발은 '겉 관리 + 속 영양'을 같이 봐요. 겉은 스킨케어, 속은 "
          "① 콜라겐·보습 ② 항산화 ③ 모발 영양 세 갈래예요.",
  "picks": [
   ("트루 콜라겐", "피부 탄력", "'콜라겐'·'피부 건강' 분류예요. 30포 구성이에요."),
   ("트루 세라마이드", "피부 보습", "'피부 보습·자외선 손상 보호' 분류예요."),
   ("아세로라 C", "항산화", "콜라겐 합성을 받쳐 주는 비타민C 자리예요. 300정 100일분.")],
  "why": "콜라겐 · 보습(세라마이드) · 항산화(비타민C)로 피부의 세 자리를 나눠 채우는 "
         "구성이에요.",
  "order": "콜라겐과 세라마이드는 저녁, 비타민C는 낮에 나눠 드시면 습관이 되기 쉬워요.",
  "caution": "트루 세라마이드는 자외선 차단제를 대신하지 않아요. 탈모가 갑자기 심해지면 "
             "피부과 진료가 먼저예요.",
  "next": "건조한지 탄력인지, 모발까지 같이 볼지 알려주시면 순서를 잡아 드릴게요.",
  "more": ["오늘도 눈부시게 글루타치온 (톤·광채)", "판토블렌드 (모발·손톱)",
           "새티니크 (두피·모발 겉 관리)", "더블엑스"]},
 {"key": "diet", "title": "다이어트·체지방",
  "keys": ("다이어트", "체지방", "체중", "살 빼", "살빼", "뱃살", "감량", "몸무게",
            "슬림", "체형"),
  "head": "다이어트 영양제는 '빼 주는 약'이 아니라 '식사·운동을 받쳐 주는 도구'예요. "
          "끼니 대용 · 식이섬유 · 체지방 관리 세 자리로 나눠 보세요.",
  "picks": [
   ("슬림스마트", "체지방 관리", "'체지방 관리' 분류예요. 180정 30일분."),
   ("바디키 식사대용 쉐이크", "끼니 대용",
    "한 끼를 대신하는 체중조절용 쉐이크예요. 4가지 맛, 14포 구성."),
   ("화이버 비츠 플러스", "식이섬유·포만감", "식사 전 식이섬유로 포만감을 채우는 자리예요.")],
  "why": "체지방(슬림스마트) · 끼니(바디키) · 식이섬유로 식사를 무리하게 줄이지 않고 "
         "칼로리와 포만감을 같이 보는 구성이에요.",
  "order": "식사 20~30분 전 식이섬유, 끼니는 하루 한 끼만 대용, 슬림스마트는 라벨 양을 지켜 드세요.",
  "caution": "끼니를 두 끼 이상 대신하면 영양이 부족해질 수 있어요. 임신·수유 중이거나 "
             "질환이 있으면 전문가와 상의하세요.",
  "next": "하루 몇 끼 먹고 운동을 얼마나 하는지 알려주시면 구성을 바꿔 드릴게요.",
  "more": ["씨엘에이", "스키니버닝 상큼자몽 시네트롤", "카보 저스트", "슬림 팩",
           "밸런스 위드인 슬림핏"]},
 {"key": "kids", "title": "어린이·성장기",
  "keys": ("어린이", "아이 키", "아이 영양", "아이가", "아기", "유아", "성장기", "키 크", "키가 크",
            "초등", "청소년", "뉴트리키즈", "학생", "아이한테"),
  "head": "아이 영양은 '기본 비타민·무기질'을 바탕에 깔고, 잘 안 먹는 것만 하나씩 "
          "보충하는 쪽이 좋아요. 양은 꼭 연령별 라벨을 지켜 주세요.",
  "picks": [
   ("뉴트리키즈 비타민 무기질", "기본 영양", "어린이 기본 비타민·무기질. 120정 30일분."),
   ("뉴트리키즈 오메가-3 젤리", "오메가-3", "아이용 오메가-3 젤리예요. 72개 12일분."),
   ("뉴트리키즈 이뮤니티 플러스", "면역", "아이 면역 포 제품이에요. 30포 30일분.")],
  "why": "기본(비타민·무기질) 위에 아이가 잘 안 먹는 것(생선·면역)만 얹는 구성이에요.",
  "order": "아침 식후에 기본, 저녁에 오메가-3 — 아이가 스스로 챙기기보다 보호자가 함께 챙겨 주세요.",
  "caution": "아이가 함부로 꺼내 먹지 않게 보관하고, 질환이 있으면 소아과와 상의하세요. "
             "어린이 유산균 전용 제품은 따로 없어요.",
  "next": "아이 나이와 편식하는 음식(채소·생선·우유)을 알려주시면 딱 그것만 추려 드릴게요.",
  "more": ["뉴트리키즈 푸로틴 베리 (단백질)", "그로잉랩 스타터팩",
           "내 눈에 하트충전 젤리"]},
 {"key": "sleep", "title": "수면·스트레스",
  "keys": ("수면", "잠이", "잠을", "불면", "숙면", "뒤척", "자다가", "스트레스",
            "긴장", "예민", "불안", "잠들기"),
  "head": "잠은 영양제보다 '자기 전 화면 끄기 · 카페인 시간' 같은 습관이 먼저예요. "
          "그 위에 수면 · 긴장 완화 · 마그네슘 자리를 얹으면 좋아요.",
  "picks": [
   ("굿 슬립 밸런스", "수면 건강", "'수면 건강' 분류예요. 90정 30일분·270정 90일분."),
   ("마그네슘+릴랙스", "스트레스로 인한 긴장 완화",
    "'스트레스 관리' 분류예요. 30포 30일분."),
   ("칼맥 디", "마그네슘·칼슘 기본", "마그네슘을 기본 영양으로 채우는 자리예요.")],
  "why": "수면(굿 슬립) · 긴장 완화(마그네슘+릴랙스) · 기본 미네랄(칼맥)로 나눈 구성이에요. "
         "마그네슘이 겹치니 칼맥과 릴랙스 중 하나만 고르세요.",
  "order": "굿 슬립은 잠들기 30분 전, 마그네슘은 저녁 식후가 편해요.",
  "caution": "코골이·수면무호흡이 의심되거나 잠이 몇 주째 안 오면 병원 검사가 먼저예요. "
             "졸림이 남으면 운전을 피하세요.",
  "next": "잠드는 데 오래 걸리는지, 자다 깨는지 알려주시면 더 맞춰 드릴게요.",
  "more": ["비타민 비 플러스 (낮 피로)", "더블엑스", "아세로라 C"]},
 {"key": "brain", "title": "두뇌·기억력",
  "keys": ("기억력", "기억이", "집중력", "집중이", "두뇌", "건망증", "깜빡", "머리 회전",
            "치매"),
  "head": "기억·집중은 혈행과 수면의 영향을 크게 받아요. 영양은 ① 혈행 ② 레시틴 "
          "③ 기본 영양으로 받치면 좋아요.",
  "picks": [
   ("징코 엠", "혈행·두뇌", "'두뇌/기억력'·'혈행' 분류예요. 60캡슐 30일분."),
   ("뉴트리 마린 오메가-3", "혈행", "'혈행'·'중성지질' 분류로 함께 챙기는 기본이에요."),
   ("츄어블 레시틴", "레시틴", "'레시틴' 분류예요. 120정 30일분.")],
  "why": "혈행(징코·오메가-3)과 레시틴을 같이 보는 구성이에요.",
  "order": "식후에 나눠 드세요. 징코·오메가-3는 항응고제와 상호작용이 있어 확인이 필요해요.",
  "caution": "깜빡함이 갑자기 심해졌다면 영양제보다 진료가 먼저예요. 항응고제·아스피린을 "
             "드시면 전문가와 상의하세요.",
  "next": "잠은 잘 자는지 알려주시면 기억·집중에 뭐가 더 영향을 주는지 같이 보겠습니다.",
  "more": ["코큐텐", "비타민 비 플러스", "더블엑스"]},
 {"key": "nose", "title": "코 건강",
  "keys": ("코 건강", "코가", "코막", "코막힘", "비염", "재채기", "알레르기 비염"),
  "head": "코막힘·재채기는 환경(먼지·건조) 관리가 반이에요. 영양은 코 건강 · 면역 · "
          "항산화 세 자리로 받치면 좋아요.",
  "picks": [
   ("앨로케어", "코 건강", "'코 건강' 분류예요. 180정 30일분."),
   ("이뮤니티 에키네시아", "면역 기능", "'면역 기능 증진' 분류예요. 14포·56포."),
   ("아세로라 C", "항산화", "환절기 기본 비타민C예요.")],
  "why": "코 건강(앨로케어) · 면역(에키네시아) · 항산화로 나눈 구성이에요.",
  "order": "식후에 나눠 드세요. 에키네시아는 2~4주 집중이 무난해요.",
  "caution": "알레르기 비염은 진료·환경 관리가 우선이에요. 코피가 잦거나 냄새를 못 맡으면 "
             "이비인후과 진료를 받으세요.",
  "next": "어떤 때 심해지는지(아침·밤·먼지) 알려주시면 환경 쪽도 같이 보겠습니다.",
  "more": ["프로바이오틱스", "더블엑스", "면역 톡! 비타민D"]},
 {"key": "aging", "title": "항산화·노화 관리",
  "keys": ("항산화", "노화", "안티에이징", "활성산소", "늙", "젊어"),
  "head": "항산화는 '한 제품'보다 색이 다른 채소·과일과 비타민C·E·코엔자임Q10을 "
          "골고루 나눠 챙기는 쪽이 좋아요.",
  "picks": [
   ("아세로라 C", "비타민C 항산화", "천연 비타민C 제품이에요. 300정 100일분."),
   ("코큐텐", "코엔자임Q10", "'항산화'·'혈압' 분류예요. 90캡슐 30일분."),
   ("오늘도 눈부시게 글루타치온", "글루타치온", "'글루타치온' 분류예요. 30매 구성.")],
  "why": "비타민C · Q10 · 글루타치온으로 서로 다른 항산화 자리를 번갈아 채우는 구성이에요.",
  "order": "아침 식후 비타민C, 저녁 식후 Q10·글루타치온이 무난해요.",
  "caution": "항산화 제품도 정해진 양을 넘기지 마세요. 임신·수유 중이거나 약을 드시면 "
             "전문가와 상의하세요.",
  "next": "피부 톤·기력 중 어느 쪽이 더 신경 쓰이는지 알려주시면 그쪽으로 모아 드릴게요.",
  "more": ["갈 이 비타민 (비타민E)", "파셀레늄 이", "카로틴 플러스", "더블엑스"]},
]

_ASK_INTENTS = [
 ("price", ("가격", "얼마", "비싸", "pv", "bv", "할인", "프로모션", "스마트오더")),
 ("howto", ("어떻게 먹", "먹는 법", "먹는법", "복용", "섭취", "언제 먹", "몇 정", "하루",
            "사용법", "쓰는 법", "어떻게 쓰", "언제", "몇 분", "시간")),
 ("ingredient", ("성분", "원료", "함량", "뭐가 들", "들어있", "들어 있")),
 ("caution", ("부작용", "주의", "임산부", "수유", "어린이", "아이", "알레르기", "간", "신장",
              "먹어도", "괜찮")),
 ("compare", ("비교", "차이", "어느 게", "뭐가 더", "대신", "vs")),
 ("combo", ("같이", "조합", "함께", "세트", "패키지", "묶어")),
 ("target", ("누가", "대상", "몇 살", "연령", "어떤 사람", "추천 대상")),
 ("effect", ("효능", "효과", "좋아", "도움", "왜 먹", "개선", "왜 좋")),
]

_ASK_FOLLOW = ("그거", "그건", "그럼", "그 제품", "이거", "이건", "그쪽", "거기", "그게", "그 제품은")

# --- 세부 스펙 ("유산균 몇 살부터?", "치약 1세트 몇 개?") --------------------
#   amway.co.kr 상품 페이지의 '제품 요약'·'상품 필수정보' 본문에서 실제로 확인한
#   내용만 적는다(2026-12-12 확인).  가격·PV 는 여기 적지 않는다 — 늘 실시간 조회.
_ASK_SPECS = {
    "프로바이오틱스": [
        {"keys": ("몇 살", "몇살", "몇개월", "개월", "아이", "어린이", "유아", "아기",
                  "키즈", "학생", "청소년", "연령", "나이"),
         "label": "아이·연령",
         "text": "공식 상품 필수정보에는 '최소 연령' 표기가 없어요. 대신 ‘어린이가 함부로 "
                 "섭취하지 않도록 1일 섭취량과 방법을 지도하세요’, ‘질환이 있거나 의약품을 "
                 "먹고 있으면 전문가 상담 후 섭취하세요’라고 적혀 있어요. 그래서 아이에게 "
                 "처음 줄 때는 소아과·약사와 먼저 상의하는 게 안전해요. (사이트에서 "
                 "‘키즈유산균’으로는 어린이 전용 제품이 검색되지 않아요. 어린이 라인은 "
                 "뉴트리키즈예요 — 뉴트리키즈 이뮤니티 플러스 30포, 30일분.)"},
        {"keys": ("몇 개", "몇개", "개입", "몇 포", "몇포", "구성", "세트", "들어있",
                  "들어 있", "용량", "몇 박스", "한 박스"),
         "label": "구성·개수",
         "text": "프로바이오틱스는 30포(1.5g×30포=45g, 30일분)와 90포(90일분) 두 가지예요. "
                 "1박스(1세트)에 30포 또는 90포가 들어 있어요."},
        {"keys": ("하루", "1일", "몇 번", "언제", "먹는", "섭취"),
         "label": "먹는 법",
         "text": "1일 1회 1포를 그대로 또는 찬물·찬 음료와 함께 먹어요. 1포에 100억 CFU가 "
                 "들어 있어요."},
        {"keys": ("보관", "유통기한", "소비기한"),
         "label": "보관",
         "text": "직사광선을 피한 서늘하고 건조한 곳, 어린이 손이 닿지 않는 곳에 보관하세요."},
        {"keys": ("종류", "라인", "다른", "어떤 게", "차이"),
         "label": "장 건강 라인",
         "text": "장 건강 라인은 프로바이오틱스(30포·90포), 밸런스 위드인 이뮤니티·슬림핏"
                 "(각 30캡슐)·더블유(30포), 마이크로바이옴 1~6(각 30포), 비긴(30포), "
                 "뉴트리 화이버 파우더(30포)처럼 나뉘어 있어요."},
    ],
    "글리스터": [
        {"keys": ("몇 개", "몇개", "개입", "몇 세트", "구성", "세트", "들어있", "들어 있"),
         "label": "세트 구성·개수",
         "text": "치약은 세트마다 개수가 달라요 — ① 낱개: 글리스터 프로액션 컴플리트 치약 "
                 "200g 1개입 ② 여행용: 같은 치약 50g×6개입 ③ 글리스터 에센셜 선물세트: "
                 "200g 2개 + 50g 2개 = 모두 4개입. 그래서 1세트에 1개·4개·6개로 달라요."},
        {"keys": ("불소", "성분", "어린이", "아이", "몇 살", "몇살", "유아"),
         "label": "불소·아이",
         "text": "프로액션 컴플리트 치약 200g은 의약외품이고 불소 950ppm이 들어 있어요. "
                 "아이와 함께 쓸 때는 삼키지 않도록 보호자가 봐 주세요."},
        {"keys": ("주문", "구매", "제한", "몇 개까지", "몇개까지"),
         "label": "주문 단위",
         "text": "낱개 치약은 조당 48개까지 주문할 수 있고, 12개 단위로 주문하면 랩핑해서 "
                 "출고돼요."},
    ],
    "더블엑스": [
        {"keys": ("몇 정", "몇정", "몇 개", "몇개", "구성", "세트", "들어있", "들어 있"),
         "label": "구성·개수",
         "text": "더블엑스는 3팩 구성(멀티비타민·멀티미네랄·식물영양소)이고 124정×3팩 "
                 "31일분이에요. 팩마다 한 정씩 먹는 구조예요."},
    ],
    "뉴트리 파이토 푸로틴": [
        {"keys": ("용량", "몇 g", "몇g", "구성", "스푼", "몇 인분", "세트"),
         "label": "용량·구성",
         "text": "뉴트리 파이토 푸로틴은 900g 통이 기본이고, 450g과 스틱(14포) 구성도 있어요."},
    ],
}

_ASK_AGE_WORDS = ("몇 살", "몇살", "몇개월", "개월", "연령", "나이", "아이", "어린이",
                  "유아", "아기", "키즈", "학생", "청소년")
_ASK_COUNT_WORDS = ("몇 개", "몇개", "개입", "구성", "세트", "들어있", "들어 있",
                    "몇 포", "몇포", "몇 정", "몇정", "용량")
# 한 글자 별칭(장·간·물·뼈·퀸)은 낱말일 때만 제품으로 본다 — '옷장'의 장, '시간'의 간,
# '선물'의 물처럼 다른 낱말 속 글자에 걸리면 엉뚱한 제품이 나온다.
_ASK_PARTICLES = ("이", "가", "은", "는", "을", "를", "에", "의", "도", "와", "과",
                  "로", "으로", "만", "부터", "까지", "보다", "처럼", "랑", "이랑",
                  "하고", "한테", "께", "에서", "에게", "이라", "라고", "입니다",
                  "이에요", "예요", "야", "요", "이나", "나")
_ASK_TRIM = "?!.,~…·\"'()[]{}<>"


def _ask_tokens(question):
    return [t.strip(_ASK_TRIM) for t in re.split(r"\s+", str(question or "").lower())
            if t.strip(_ASK_TRIM)]


def _ask_alias_hit(alias, q_nospace, tokens):
    """별칭이 질문에 실제로 나왔는가.

    두 글자 이상은 지금처럼 붙여 쓴 글자로 찾고(더블엑스·유산균), 한 글자짜리는
    낱말로만 인정한다('장 건강'은 되고 '옷장'은 안 된다).
    """
    a = re.sub(r"\s+", "", str(alias or "").lower())
    if not a:
        return False
    if len(a) >= 2:
        return a in q_nospace
    for token in tokens:
        if token == a:
            return True
        for suffix in _ASK_PARTICLES:
            if token == a + suffix:
                return True
    return False


def _ask_clean(text, limit=160):
    text = str(text or "").replace("\u200b", "").replace("\ufeff", "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _http_text(url, timeout, limit=400000):
    """짧은 타임아웃으로 글만 받아 온다. 실패하면 None (상담은 계속된다)."""
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                      "Mobile/15E148 Safari/604.1",
        "Accept": "text/markdown,text/plain,text/html;q=0.9,*/*;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(limit)
        return raw.decode("utf-8", "replace")
    except Exception:
        return None


def _ask_live_pace():
    """조회를 0.6초 간격으로 늘어놓는다. 연달아 던지면 r.jina.ai 가 429로 막는다."""
    with _ASK_LIVE_LOCK:
        now = time.time()
        wait = max(0.0, _ASK_LIVE_PACE[0] - now)
        _ASK_LIVE_PACE[0] = max(now, _ASK_LIVE_PACE[0]) + 0.6
    if wait > 0:
        time.sleep(wait)


def _ask_live_search(term, fresh=False):
    """amway.co.kr 검색 결과에서 '제품명 (규격) + 가격' 을 뽑는다.

    성공은 6시간 캐시, 실패는 5분만 기억한다 — 일시적으로 막힌 것을 6시간
    끌고 가면 그동안 가격 없이 답하게 되기 때문이다. fresh=True 면 캐시를 건너뛰고
    다시 받아 온다(실패 직후 한 번 더 시도할 때).
    """
    key = _ask_clean(term, 60)
    if not key:
        return None
    now = time.time()
    with _ASK_LIVE_LOCK:
        hit = _ASK_LIVE_CACHE.get(key)
        if hit and not fresh and now - hit[0] < (hit[2] if len(hit) > 2 else _ASK_LIVE_TTL):
            return hit[1]
    url = "https://r.jina.ai/https://www.amway.co.kr/search?text=" + \
        urllib.parse.quote(key)
    _ask_live_pace()
    md = _http_text(url, _ASK_LIVE_TIMEOUT)
    if not md:
        # 한 번 튕기거나 느릴 때가 있다(429·순간 지연) — 잠깐 쉬었다 한 번만 더.
        time.sleep(1.0)
        _ask_live_pace()
        md = _http_text(url, _ASK_LIVE_TIMEOUT + 2)
    items = []
    if md:
        seen = set()
        for m in re.finditer(r"\[([^\]\n]{2,90}?)\*\*([\d,]+) 원\*\*\]"
                             r"\((https://www\.amway\.co\.kr/[^)\s]+)\)", md):
            name = _ask_clean(m.group(1), 80)
            if not name or name in seen:
                continue
            seen.add(name)
            items.append({"name": name,
                          "price": int(m.group(2).replace(",", "")),
                          "url": m.group(3).split("?")[0]})
            if len(items) >= 6:
                break
    if items:
        # 검색 결과 아래에 붙는 '함께 본 상품'까지 잡혀 온다 — 검색어가 들어간
        # 제품이 하나라도 있으면 그 제품만 남긴다.
        k = key.lower()
        hit = [i for i in items if k in i["name"].lower()]
        if hit:
            items = hit
    data = {"term": key, "items": items,
            "checked": datetime.now(SEOUL).strftime("%m/%d %H:%M")} if items else None
    with _ASK_LIVE_LOCK:
        _ASK_LIVE_CACHE[key] = (now, data,
                                _ASK_LIVE_TTL if data else _ASK_LIVE_MISS_TTL)
        if len(_ASK_LIVE_CACHE) > 200:
            for old in list(_ASK_LIVE_CACHE)[:50]:
                _ASK_LIVE_CACHE.pop(old, None)
    return data


def _ask_live_pv(url):
    """제품 상세 페이지의 PV/BV. 가격·PV 질문일 때만 부른다. 6시간 캐시."""
    now = time.time()
    with _ASK_LIVE_LOCK:
        hit = _ASK_PAGE_CACHE.get(url)
        if hit and now - hit[0] < _ASK_LIVE_TTL:
            return hit[1]
    md = _http_text("https://r.jina.ai/" + url, _ASK_LIVE_TIMEOUT)
    pv = bv = None
    if md:
        m = re.search(r"PV\s*:\s*([\d,]+)\s*BV\s*:\s*([\d,]+)", md)
        if m:
            pv = int(m.group(1).replace(",", ""))
            bv = int(m.group(2).replace(",", ""))
    data = {"pv": pv, "bv": bv} if pv else None
    with _ASK_LIVE_LOCK:
        _ASK_PAGE_CACHE[url] = (now, data)
    return data


def _ask_match_product(question):
    q = re.sub(r"\s+", "", question.lower())
    tokens = _ask_tokens(question)
    best, best_len = None, 0
    for p in _ASK_PRODUCTS:
        for alias in p["alias"]:
            a = re.sub(r"\s+", "", alias.lower())
            if a and len(a) > best_len and _ask_alias_hit(alias, q, tokens):
                best, best_len = p, len(a)
    return best


def _ask_intents(question):
    q = question.lower()
    return {name for name, words in _ASK_INTENTS if any(w in q for w in words)}


def _ask_topic(question):
    q = question.lower()
    for words, text in _ASK_TOPICS:
        if any(w in q for w in words):
            return text
    return ""


def _ask_product_by_name(name):
    key = _ask_clean(name, 40)
    return next((p for p in _ASK_PRODUCTS if p["name"] == key), None)


# --- 고민 컨설팅 매칭·조회·답변 -----------------------------------------------
#   '눈에 좋은 영양제?'처럼 제품 이름 없이 고민·부위·상황을 물으면 여기서 받는다.
#   몸·부위 낱말만으로 걸린 제품(칼맥 디의 '뼈', 밀크씨슬의 '간')은 질문자가 그
#   제품을 콕 집은 것이 아니라서, 제품 상담 대신 조합 컨설팅으로 답한다.
_ASK_SOFT_ALIAS = {
    "눈", "눈 건강", "피부", "간", "간 건강", "장", "뼈", "관절", "칼슘", "마그네슘",
    "면역", "감기", "환절기", "소화", "변비", "혈행", "숙취", "모발", "체지방",
    "혈압", "혈당", "다이어트", "단백질", "식이섬유", "피로", "기력", "수면",
    "스트레스", "노화", "항산화", "콜레스테롤", "체중", "효소", "탄력", "리프팅",
    "주름", "보습", "홈케어",
}

# 앱 사용법 질문에 쓰이는 낱말 — 여기 걸리면 고민 컨설팅으로 보지 않는다
# ('도장이 안 찍혀요'를 '장이'로 읽어 장 건강 상담을 하던 것을 막는다).
_ASK_APP_WORDS = ("도장", "옷장", "코인", "10코어", "십코어", "라운지", "소원", "약속",
                  "피드", "사진", "타이머", "시상식", "단상", "전광판", "리본", "캐릭터",
                  "출석", "랭킹")

# 건강 낱말 — 내장 컨설팅에 없는 고민이 들어왔을 때만 쓴다(실시간 검색으로 안내).
_ASK_HEALTH_WORDS = (
    "무릎", "어깨", "허리", "손목", "발목", "발바닥", "종아리", "팔꿈치", "목이",
    "잇몸", "치아", "입냄새", "배가", "속이", "가슴이", "붓기", "부종", "빈혈",
    "어지럼", "두통", "편두통", "신장", "방광", "전립선", "갑상선", "당뇨", "혈당",
    "콧속", "귀", "피로", "스트레스", "수면", "탈모", "여드름", "아토피", "간지럼",
)


def _ask_soft_only(question, product):
    """그 제품이 몸·부위 낱말(눈·피부·간…)로만 잡혔는가."""
    q = re.sub(r"\s+", "", str(question or "").lower())
    tokens = _ask_tokens(question)
    for alias in product["alias"]:
        a = re.sub(r"\s+", "", alias.lower())
        if a and _ask_alias_hit(alias, q, tokens) and a not in _ASK_SOFT_ALIAS:
            return False
    return True


def _ask_consult_match(question):
    """질문에 나온 고민 낱말 중 가장 긴 것에 맞는 컨설팅 주제."""
    q = str(question or "").lower()
    # 앱 사용법 질문('도장이 안 찍혀요')이 '장이'·'장에' 같은 글자에 걸리지 않게 먼저 막는다.
    if any(w in q for w in _ASK_APP_WORDS):
        return None
    q_nospace = re.sub(r"\s+", "", q)
    best, best_len = None, 0
    for topic in _ASK_CONSULT:
        for key in topic["keys"]:
            k = key.lower()
            if (k in q or re.sub(r"\s+", "", k) in q_nospace) and len(k) > best_len:
                best, best_len = topic, len(k)
    return best


def _ask_consult_history(history):
    """앞 대화에서 다룬 고민 주제 — '그럼 그거 가격은?' 같은 후속 질문용."""
    for turn in reversed(history[-4:]):
        key = _ask_clean(turn.get("concern"), 20)
        if key:
            topic = next((t for t in _ASK_CONSULT if t["key"] == key), None)
            if topic:
                return topic
        for text in (turn.get("q"), (turn.get("a") or "")[:80]):
            topic = _ask_consult_match(text or "")
            if topic:
                return topic
    return None


def _ask_consult_live(topic, question, limit=3):
    """추천 제품의 지금 가격을 amway.co.kr에서 확인한다.

    기본은 대표 제품 하나만, 가격을 묻는 질문이면 추천 제품 전부(최대 3개)를
    동시에 조회해 기다리는 시간을 한 번으로 맞춘다.
    """
    wants_price = any(w in question for w in ("가격", "얼마", "pv", "PV", "비싸", "값"))
    names = [p[0] for p in topic["picks"]][:limit]
    if not wants_price:
        names = names[:1]
    if os.environ.get("WEZEST_LIVE_LOOKUP") == "0":
        return []
    results = {}

    def work(name):
        try:
            prod = _ask_product_by_name(name)
            term = prod["search"] if prod else name
            found = _ask_live_search(term)
            if found and found.get("items"):
                results[name] = found
        except Exception:
            traceback.print_exc()

    threads = [threading.Thread(target=work, args=(n,), daemon=True) for n in names]
    for t in threads:
        t.start()
    deadline = time.time() + _ASK_LIVE_TIMEOUT + 4.5
    for t in threads:
        t.join(max(0.1, deadline - time.time()))
    if not results:
        # 한 번에 안 되면 대표 제품만 캐시를 건너뛰고 한 번 더 시도한다
        # (amway.co.kr 이 r.jina.ai 를 통해 간헐히 늦게 답할 때가 있다).
        try:
            name = names[0]
            prod = _ask_product_by_name(name)
            found = _ask_live_search(prod["search"] if prod else name, fresh=True)
            if found and found.get("items"):
                results[name] = found
        except Exception:
            traceback.print_exc()
    return [(n, results[n]) for n in names if n in results]


def _ask_consult_context(topic, lives):
    """LLM에게 주는 고민 컨설팅 자료 — 여기 있는 제품만 쓰도록 못박는다."""
    parts = ["[건강 고민 컨설팅] 주제: %s" % topic["title"],
             "기본 구성: " + " / ".join("%s (%s)" % (p[0], p[1]) for p in topic["picks"]),
             "왜 이 조합: " + topic["why"],
             "먹는 순서: " + topic["order"],
             "주의: " + topic["caution"],
             "더 챙길 수 있는 것: " + " / ".join(topic.get("more") or [])]
    for name, found in lives:
        rows = [i["name"] for i in found["items"][:3]]
        parts.append("[실시간 조회 · amway.co.kr %s · %s] %s" % (
            found["checked"], name, ", ".join(rows)))
    parts.append("[중요] 위 제품만 쓰고, 목록에 없는 제품·성분·수치를 지어내지 마세요. "
                 "치료·완치·예방 표현 금지. 없는 제품은 '공식 사이트 확인 필요'라고 말하세요.")
    return "\n".join(parts)


def _ask_consult_prices(lives, checked=None):
    """확인한 제품의 지금 가격 줄. 확인한 게 없으면 빈 목록.

    검색 결과에는 프로모션 묶음·비슷한 제품도 섞여 오므로, 찾은 제품 이름이
    들어간 것을 먼저 보여 주고 프로모션 상품은 뒤로 뺀다.
    """
    rows, stamp = [], ""
    for name, found in lives:
        stamp = stamp or found.get("checked", "")
        key = re.sub(r"\s+", "", name)[:6]
        items = [i for i in found["items"] if "프로모션" not in i["name"]] or found["items"]
        items = sorted(items, key=lambda i: 0 if key in re.sub(r"\s+", "", i["name"]) else 1)
        for item in items[:2]:
            rows.append("  - %s — %s원" % (item["name"], format(item["price"], ",")))
    if not rows:
        return []
    return ["· 지금 가격 (amway.co.kr %s 확인)" % (checked or stamp)] + rows


def _ask_consult_answer(topic, lives, question):
    """고민 → 제품 · 조합 · 이유 · 순서 · 가격을 컨설팅 톤으로 정리한다."""
    q = question or ""
    wants_price = any(w in q for w in ("가격", "얼마", "pv", "PV", "비싸", "값"))
    wants_more = any(w in q for w in ("더 ", "또 ", "다른 ", "추가", "그 외", "그외", "더있", "더 있"))
    short_follow = len(q) <= 25
    prices = _ask_consult_prices(lives)

    # 가격만 물은 짧은 후속 질문 — 조합 설명을 다시 붙이지 않는다
    if short_follow and wants_price:
        lines = ["💛 %s — 지금 가격이에요." % topic["title"]]
        if prices:
            lines.extend(prices)
        else:
            lines.append("· 지금은 amway.co.kr 조회가 안 됐어요. 잠시 뒤 제품 이름으로 다시 "
                         "물어봐 주시면 바로 확인해 드릴게요.")
        lines.append("· 가격·PV는 프로모션에 따라 달라질 수 있어 주문 화면에서 한 번 더 확인하세요.")
        lines.append("· 같이 먹으면 좋은 조합이 궁금하면 ‘같이 먹으면 좋은 거 더 있어요?’라고 "
                     "물어봐 주세요.")
        return "\n".join(lines)

    # '더 챙길 게 있나요' 후속 질문
    if short_follow and wants_more:
        lines = ["💛 %s — 지금 구성에 하나둘 더 얹는다면" % topic["title"]]
        lines.append("· 기본은  " + " + ".join(p[0] for p in topic["picks"]))
        for extra in (topic.get("more") or [])[:4]:
            lines.append("· 추가  " + extra)
        lines.append("· 하나씩만  한 번에 다 늘리지 말고 2주 간격으로 하나씩 추가하세요. "
                     "그래야 몸에 맞는지 확인할 수 있어요.")
        lines.append("· 가격  제품 이름을 그대로 물어봐 주시면 amway.co.kr에서 바로 확인해 드려요.")
        return "\n".join(lines)

    lines = ["💛 %s — 이렇게 골라 보세요" % topic["title"]]
    lines.append("· 먼저  " + topic["head"])
    for i, pick in enumerate(topic["picks"]):
        name, role, detail = pick
        lines.append("· %s %s — %s  %s" % ("①②③"[i], name, role, detail))
    lines.append("· 왜 이 조합  " + topic["why"])
    lines.append("· 먹는 순서  " + topic["order"])
    lines.append("· 주의  " + topic["caution"])
    if prices:
        lines.extend(prices)
    else:
        lines.append("· 지금 가격  제품 이름을 그대로 물어봐 주시면 amway.co.kr에서 바로 "
                     "확인해 드려요.")
    more = (topic.get("more") or [])[:3]
    if more:
        lines.append("· 더 챙길 수 있어요  " + " / ".join(more))
    lines.append("· 다음 단계  " + topic["next"])
    lines.append("제품 안내는 참고용이에요. 건강 고민·복용 중인 약이 있으면 "
                 "전문가와 함께 결정하세요.")
    return "\n".join(lines)


def _ask_concern_word(question):
    """내장 컨설팅에 없는 고민 낱말 — 있을 때만 실시간 검색으로 안내한다."""
    q = str(question or "")
    for word in _ASK_HEALTH_WORDS:
        if word in q:
            return word
    return ""


def _ask_concern_term(question):
    """고민 질문에서 amway.co.kr 에 던질 검색어 — 묻는 말(영양제·추천·좋은…)을 뺀다."""
    text = str(question or "").lower()
    for word in ("영양제", "건강기능식품", "건강기능식", "보충제", "추천해줘", "추천", "좋은",
                 "좋아요", "좋을까", "뭐가", "뭐예요", "있을까", "있나요", "있어요", "알려줘",
                 "알려주세요", "먹으면", "먹어야", "챙기", "도움", "어떤", "같이"):
        text = text.replace(word, " ")
    text = _ask_clean(re.sub(r"[?!.,~…·\"'()]+", " ", text), 20)
    return text if len(re.sub(r"\s", "", text)) >= 2 else ""


def _ask_concern_answer(question):
    """모르는 고민도 amway.co.kr 검색으로 찾아 보고, 없으면 다룰 수 있는 주제를 알린다."""
    word = _ask_concern_word(question)
    if not word:
        # 건강 낱말이 없어도 '수족냉증 영양제'처럼 영양제를 찾는 질문이면 검색해 본다.
        if not any(w in str(question or "") for w in ("영양제", "건강기능식", "보충제")):
            return ""
        word = _ask_concern_term(question)
        if not word:
            return ""
    found = None
    if os.environ.get("WEZEST_LIVE_LOOKUP") != "0":
        try:
            found = _ask_live_search(word)
        except Exception:
            traceback.print_exc()
    lines = ["💛 ‘%s’ 고민이시군요 — 제가 확인한 범위에서 정리해 드릴게요." % word]
    if found and found.get("items"):
        lines.append("· amway.co.kr에서 ‘%s’로 찾은 제품이에요 (%s 기준)"
                     % (found["term"], found["checked"]))
        lines.extend(_ask_fmt_price(found["items"], None, 4))
        lines.append("· 얼마나 오래됐는지, 어떤 때 심해지는지 알려주시면 이 중에서 골라 "
                     "조합까지 짜 드릴게요.")
    else:
        lines.append("· amway.co.kr 건강고민별 분류에도 이 고민으로 묶인 제품은 없었어요. "
                     "지어내지 않고 그대로 말씀드려요.")
        lines.append("· 대신 이 주제는 바로 제품·조합까지 짜 드릴 수 있어요 — 눈, 여성(자궁·생리·"
                     "갱년기·임신 준비), 장·소화, 뼈·관절, 혈행·콜레스테롤, 피로·간, 면역·"
                     "환절기, 피부·모발, 다이어트·체지방, 어린이, 수면·스트레스, 두뇌, 코 건강.")
    lines.append("제품 안내는 참고용이에요. 건강 고민·복용 중인 약이 있으면 "
                 "전문가와 함께 결정하세요.")
    return "\n".join(lines)


_ASK_SEARCH_STOP = ("가격", "얼마예요", "얼마인가요", "얼마", "알려주세요", "알려줘",
                    "알려", "뭐예요", "뭐야", "무엇", "제품", "정보", "궁금해요", "궁금",
                    "있나요", "있어요", "주세요", "pv", "bv", "할인", "프로모션",
                    "스마트오더", "가격표", "비싸요", "비싼가요")


def _ask_search_term(question):
    """제품명을 모를 때 amway.co.kr 에 던질 검색어 — 묻는 말(가격·얼마…)을 빼고 남긴다."""
    text = question.lower()
    for word in _ASK_SEARCH_STOP:
        text = text.replace(word, " ")
    text = _ask_clean(re.sub(r"[?!.,~…·\"'()]+", " ", text), 24)
    if len(re.sub(r"\s", "", text)) < 2:
        return ""
    return text


def _ask_history_product(history):
    """바로 앞 대화에서 다룬 제품 — '그거 어떻게 먹어요?' 같은 후속 질문용.

    답변 본문에서 찾으면 '같이 쓰면 좋은 조합'에 나온 다른 제품이 잡힌다.
    그래서 (1) 화면이 함께 보내 준 제품 이름, (2) 앞 질문 문장 순서로만 본다.
    (2)에서는 몸·부위 낱말(눈·피부·장…)로만 걸리는 제품은 빼다 — 컨설팅 대화 뒤에
    '그거 가격은?'이 왔을 때 엉뚱한 제품으로 새지 않게.
    """
    for turn in reversed(history[-4:]):
        p = _ask_product_by_name(turn.get("product"))
        if p:
            return p
        q = str(turn.get("q") or "")
        p = _ask_match_product(q)
        if p and not _ask_soft_only(q, p):
            return p
    return None


def _ask_fmt_price(items, pv, limit=4):
    out = []
    for it in items[:limit]:
        line = "· %s — %s원" % (it["name"], format(it["price"], ","))
        if pv and it is items[0] and pv.get("pv"):
            line += " (PV %s / BV %s)" % (format(pv["pv"], ","), format(pv["bv"] or 0, ","))
        out.append(line)
    return out


def _ask_match_all(question, limit=3):
    """질문에 나온 제품을 여럿 찾는다 (별칭이 긴 것부터). '유산균이랑 더블엑스'처럼
    두 제품을 함께 물을 때 둘 다 짚어 주기 위해서."""
    q = re.sub(r"\s+", "", question.lower())
    tokens = _ask_tokens(question)
    hits = []
    for p in _ASK_PRODUCTS:
        best = 0
        for alias in p["alias"]:
            a = re.sub(r"\s+", "", alias.lower())
            if a and _ask_alias_hit(alias, q, tokens):
                best = max(best, len(a))
        if best:
            hits.append((best, p))
    hits.sort(key=lambda x: -x[0])
    out = []
    for _n, p in hits:
        if p not in out:
            out.append(p)
        if len(out) >= limit:
            break
    return out


def _ask_spec_lines(products, question, intents, limit=3):
    """제품의 세부 스펙에서 물어본 부분(연령·개수·용량·섭취)만 골라 답한다.

    '유산균 몇살아이부터먹여도되나요?' 처럼 규격·연령을 콕 집어 물으면
    내장 지식의 '이런 분께' 한 줄로는 답이 안 된다. 공식 페이지에서 확인한
    문장(_ASK_SPECS)을 그대로 짚어 준다."""
    q = question.lower()
    q_nospace = re.sub(r"\s+", "", q)
    out = []
    seen = set()
    for product in products[:2]:
        for spec in _ASK_SPECS.get(product["name"], []):
            keys = spec["keys"]
            if not any(k in q or re.sub(r"\s+", "", k) in q_nospace for k in keys):
                continue
            if spec["label"] in seen:
                continue
            seen.add(spec["label"])
            out.append("· %s  %s" % (spec["label"], spec["text"]))
            if len(out) >= limit:
                return out
    return out


def _ask_live_detail(question, products, live, limit=2):
    """상세 페이지 본문에서 질문 키워드(연령·개수·용량·섭취)가 들어간 실제 문장을 뽑는다.

    r.jina.ai 로 받은 글에서 '숫자 + 규격 낱말'이 함께 있는 짧은 문장만 고른다.
    (페이지가 이미지로만 된 경우엔 아무것도 못 찾는다 — 그때는 내장 스펙이 답한다.)"""
    url = (live or {}).get("pv_url") or ((live or {}).get("items") or [{}])[0].get("url")
    if not url or not products:
        return []
    q = question.lower()
    keys = tuple(k for k in (_ASK_AGE_WORDS + _ASK_COUNT_WORDS)
                 if k in q or re.sub(r"\s+", "", k) in re.sub(r"\s+", "", q))
    if not keys:
        return []
    now = time.time()
    with _ASK_LIVE_LOCK:
        hit = _ASK_PAGE_CACHE.get("text:" + url)
    if hit and now - hit[0] < _ASK_LIVE_TTL:
        text = hit[1]
    else:
        text = _http_text("https://r.jina.ai/" + url, _ASK_LIVE_TIMEOUT)
        with _ASK_LIVE_LOCK:
            _ASK_PAGE_CACHE["text:" + url] = (now, text)
    if not text:
        return []
    out, seen = [], set()
    for raw in re.split(r"[\n\u2022]", text):
        line = re.sub(r"\s+", " ", raw).strip(" -*\t")
        if not (8 <= len(line) <= 120) or not re.search(r"\d", line):
            continue
        if not any(k in line for k in keys):
            continue
        if line in seen:
            continue
        seen.add(line)
        out.append("· 상세페이지  " + line)
        if len(out) >= limit:
            break
    return out


def _ask_price_lines(live, pv, limit=4):
    if not live or not live.get("items"):
        return []
    rows = ["· 지금 가격 (amway.co.kr %s 기준)" % live["checked"]]
    rows.extend("  " + r for r in _ask_fmt_price(live["items"], pv, limit))
    return rows


def _ask_combo(prods, live, pv, intents):
    """두 제품을 함께 물었을 때 — 같이 먹어도 되는지, 순서, 주의를 짚는다."""
    a, b = prods[0], prods[1]
    lines = ["💛 %s + %s 같이 챙겨도 될까요?" % (a["name"], b["name"])]
    lines.append("· 결론  역할이 달라 함께 챙기는 분이 많아요. 대신 같은 성분이 겹치지 않는지 "
                 "라벨을 한 번 확인하고, 새로 시작하는 제품은 하나씩 늘리세요.")
    lines.append("· %s  %s" % (a["name"], a["howto"]))
    lines.append("· %s  %s" % (b["name"], b["howto"]))
    lines.append("· 주의  %s / %s" % (a["cautions"][0], b["cautions"][0]))
    lines.append("· 순서 팁  둘 다 식후에 드시면 잊지 않고 챙기기 쉬워요. "
                 "속이 불편하면 한 제품씩 나눠 드세요.")
    lines.extend(_ask_price_lines(live, pv, 4))
    lines.append("· 다음 단계  %s" % a["tip"])
    return "\n".join(lines)


def _ask_focus(product, intents, live, pv, question):
    """앞 대화를 이어 받은 짧은 후속 질문 — 물어본 부분만 또렷하게."""
    lines = ["💛 %s — 물어보신 부분만 짚어 드릴게요." % product["name"]]
    if "price" in intents and live:
        lines.extend(_ask_price_lines(live, pv, 4))
    if "howto" in intents or not (intents - {"price"}):
        lines.append("· " + product["howto"])
    if "ingredient" in intents:
        lines.append("· 성분  정확한 함량은 제품 라벨과 상세 페이지에 있어요. "
                     "라벨 사진을 보내주시면 같이 읽어 드릴게요.")
    if "caution" in intents:
        lines.append("· 주의  " + " / ".join(product["cautions"][:2]))
    specs = _ask_spec_lines([product], question, intents)
    if specs:
        lines.extend(specs)
    if "target" in intents or "effect" in intents:
        lines.append("· 이런 분께  %s" % product["target"])
        lines.append("· 핵심  %s" % product["gist"])
    if "price" not in intents and live and live.get("items"):
        lines.extend(_ask_price_lines(live, pv, 2))
    lines.append("· 더 궁금하면 ‘가격·PV’, ‘같이 쓰면 좋은 제품’, ‘누가 쓰면 좋나요?’ 처럼 "
                 "이어서 물어보세요.")
    return "\n".join(lines)


def _ask_local(question, products, live, history, intents):
    """LLM 없이도 '한두 줄'이 아닌 구조화된 상담 답변을 만든다."""
    product = products[0] if products else None
    pv = None
    wants_price = bool(intents & {"price"}) or "가격" in question or "얼마" in question
    if live and live.get("pv_url") and wants_price:
        pv = _ask_live_pv(live["pv_url"])
    if live:
        live["pv"] = pv

    if len(products) >= 2 and (intents & {"combo", "compare", "caution"}):
        return _ask_combo(products, live, pv, intents)

    if product and history and len(intents) <= 2 and len(question) <= 40:
        return _ask_focus(product, intents, live, pv, question)

    lines = []
    topic = "" if product else _ask_topic(question)
    if product:
        lines.append("💛 %s 상담" % product["name"])
        lines.append("핵심  %s" % product["gist"])
        # 규격·연령처럼 콕 집어 물은 것은 공식 확인값으로 먼저 답한다.
        specs = _ask_spec_lines(products, question, intents)
        lines.extend(specs)
        if not specs:
            lines.extend(_ask_live_detail(question, products, live, 2))
        if "effect" in intents or "target" in intents:
            lines.append("· 이런 분께  %s" % product["target"])
        feats = product["features"]
        if "compare" in intents:
            lines.append("· 비교 포인트  %s 와(과) 역할이 겹치는 제품은 하나만 고르세요. "
                         "함께 쓰기 좋은 조합은 %s 입니다."
                         % (product["name"], ", ".join(product["pairs"])))
            feats = feats[:2]
        lines.append("· 특징  " + " / ".join(feats))
        if "ingredient" in intents:
            lines.append("· 성분  정확한 함량은 제품 라벨과 상세 페이지에 있어요. "
                         "사진을 보내주시면 라벨 기준으로 같이 읽어 드릴게요.")
        label = "쓰는 법·관리" if product["cat"].startswith("빅제품") else "먹는 법·사용법"
        lines.append("· %s  %s" % (label, product["howto"]))
        lines.append("· 주의  " + " / ".join(product["cautions"][:2]))
        if "combo" in intents or len(lines) < 6:
            lines.append("· 같이 쓰면  " + ", ".join(product["pairs"]))
        lines.extend(_ask_price_lines(live, pv, 4))
        lines.append("· 다음 단계  %s" % product["tip"])
    else:
        if topic:
            lines.append(topic)
        else:
            lines.append("어떤 제품·고민인지 조금만 더 알려주세요. 예를 들어 "
                         "‘더블엑스 먹는 법’, ‘건조해서 가습기’, ‘아침 단백질’ 처럼 "
                         "제품 이름이나 상황을 말해 주시면 바로 좁혀 드릴게요.")
        if live and live.get("items"):
            lines.append("amway.co.kr에서 ‘%s’로 찾은 제품이에요 (%s 기준):"
                         % (live["term"], live["checked"]))
            lines.extend(_ask_fmt_price(live["items"], None, 5))
        names = ", ".join(p["name"] for p in _ASK_PRODUCTS[:8])
        lines.append("바로 안내할 수 있는 제품: " + names + " 등이에요.")

    # 후속 질문인데 제품이 안 잡혔을 때 — 앞 대화의 제품을 이어서 붙인다
    if not product:
        prev = _ask_history_product(history)
        if prev:
            lines.append("앞에서 물어보신 %s 기준으로 다시 정리하면 — %s"
                         % (prev["name"], prev["howto"]))
    lines.append("제품 안내는 참고용이에요. 건강 고민·복용 중인 약이 있으면 "
                 "전문가와 함께 결정하세요.")
    return "\n".join(lines)


# --- LLM ------------------------------------------------------------------
_ASK_LLM_ORDER = (
    ("openai", "OPENAI_API_KEY", "WEZEST_OPENAI_MODEL", "gpt-4o-mini"),
    ("gemini", "GEMINI_API_KEY", "WEZEST_GEMINI_MODEL", "gemini-2.0-flash"),
    ("anthropic", "ANTHROPIC_API_KEY", "WEZEST_ANTHROPIC_MODEL",
     "claude-3-5-haiku-latest"),
)

_ASK_SYSTEM = (
    "당신은 한국암웨이 WEZEST 팀의 제품 상담 도우미입니다. 고객(ABO와 소비자)의 "
    "질문에 한국어 존댓말로, 실제 상담사처럼 자세하고 친절하게 답합니다.\n"
    "규칙:\n"
    "1) 답은 다음 순서로 쓰세요 — 한 줄 핵심 / 성분·특징 / 먹는 법·사용법 / "
    "주의할 점 / 같이 쓰면 좋은 조합 / 다음에 물어볼 것. 각 항목은 '·' 로 시작하는 "
    "짧은 문장으로.\n"
    "2) 아래 제공된 [제품 정보]와 [실시간 조회]에 없는 가격·PV·BV·성분 수치는 "
    "지어내지 말고 '공식 사이트에서 확인이 필요하다'고 말하세요.\n"
    "3) 질병의 치료·예방·완치를 말하지 마세요. 건강 고민은 전문가 상담을 권하세요.\n"
    "4) 이전 대화에서 다룬 제품을 기억하고, 짧은 후속 질문도 그 제품 기준으로 답하세요.\n"
    "5) 350~700자, 불릿 위주. 인사말로 시작하지 말고 바로 내용으로 들어가세요.\n"
    "6) 제품 이름 없이 고민·부위·상황을 물으면(예: '눈에 좋은 영양제?', '자궁에 좋은 제품?') "
    "제공된 [건강 고민 컨설팅]의 제품만 골라 '대표 제품 → 같이 구성할 제품 → 왜 이 조합 → "
    "먹는 순서 → 주의' 순서로, 상담사가 짜 주듯 답하세요. 목록에 없는 제품은 만들지 말고, "
    "해당 고민에 공식 제품이 없으면 '공식 분류에 전용 제품은 없다'고 먼저 말하세요.\n"
    "7) '자궁에 좋다', '간을 회복시킨다'처럼 장기·질병을 직접 좋게 한다는 표현은 쓰지 말고, "
    "공식 기능성 분류(예: '눈 노화', '월경 전 증후군')와 영양 관점으로만 말하세요."
)


def _ask_llm_messages(question, history, context):
    msgs = []
    for turn in history[-_ASK_HISTORY:]:
        q = _ask_clean(turn.get("q"), 300)
        a = _ask_clean(turn.get("a"), 900)
        if q:
            msgs.append({"role": "user", "content": q})
        if a:
            msgs.append({"role": "assistant", "content": a})
    msgs.append({"role": "user",
                 "content": "[참고 자료]\n%s\n\n[질문]\n%s" % (context, question)})
    return msgs


def _ask_llm_openai(key, model, msgs):
    payload = {"model": model, "temperature": 0.4, "max_tokens": 900,
               "messages": [{"role": "system", "content": _ASK_SYSTEM}] + msgs}
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=_ASK_LLM_TIMEOUT) as resp:
        data = json.loads(resp.read(200000).decode("utf-8", "replace"))
    return (data["choices"][0]["message"]["content"] or "").strip()


def _ask_llm_gemini(key, model, msgs):
    contents = [{"role": "assistant" if m["role"] == "assistant" else "user",
                 "parts": [{"text": m["content"]}]} for m in msgs]
    payload = {"systemInstruction": {"parts": [{"text": _ASK_SYSTEM}]},
               "contents": contents,
               "generationConfig": {"temperature": 0.4, "maxOutputTokens": 900}}
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s"
        % (model, urllib.parse.quote(key)),
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=_ASK_LLM_TIMEOUT) as resp:
        data = json.loads(resp.read(200000).decode("utf-8", "replace"))
    parts = (data["candidates"][0]["content"]["parts"] or [])
    return "".join(p.get("text", "") for p in parts).strip()


def _ask_llm_anthropic(key, model, msgs):
    payload = {"model": model, "max_tokens": 900, "system": _ASK_SYSTEM,
               "messages": [{"role": "assistant" if m["role"] == "assistant" else "user",
                             "content": m["content"]} for m in msgs]}
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-api-key": key,
                 "anthropic-version": "2023-06-01"})
    with urllib.request.urlopen(req, timeout=_ASK_LLM_TIMEOUT) as resp:
        data = json.loads(resp.read(200000).decode("utf-8", "replace"))
    return "".join(b.get("text", "") for b in data.get("content", [])
                   if b.get("type") == "text").strip()


_ASK_LLM_CALLS = {"openai": _ask_llm_openai, "gemini": _ask_llm_gemini,
                  "anthropic": _ask_llm_anthropic}


_ASK_LLM_DOWN = {}          # 제공자 → 다시 시도해도 되는 시각 (실패하면 5분 쉰다)


def _ask_llm(question, history, context):
    """환경에 키가 있는 첫 제공자로 답한다. 실패하면 None (내장 상담으로 넘어간다)."""
    now = time.time()
    for engine, env_key, env_model, default_model in _ASK_LLM_ORDER:
        key = os.environ.get(env_key, "").strip()
        if not key:
            continue
        if _ASK_LLM_DOWN.get(engine, 0) > now:
            continue
        model = os.environ.get(env_model, "").strip() or default_model
        try:
            answer = _ASK_LLM_CALLS[engine](key, model,
                                            _ask_llm_messages(question, history, context))
            if answer and len(answer) > 40:
                _ASK_LLM_DOWN.pop(engine, None)
                return engine, answer
        except Exception:
            traceback.print_exc()
            # 키가 틀렸거나 그 서비스에 못 닿으면 5분간은 건너뛴다
            # (질문마다 14초를 기다리게 하지 않으려고)
            _ASK_LLM_DOWN[engine] = now + 300
    return None, None


def _ask_llm_configured():
    return next((e for e, k, _m, _d in _ASK_LLM_ORDER if os.environ.get(k, "").strip()),
                "")


def _ask_context(products, live, topic):
    parts = []
    for product in products[:3]:
        parts.append("[제품 정보] %s (%s)\n%s\n특징: %s\n먹는 법·사용법: %s\n주의: %s\n"
                     "같이 쓰면: %s\n추천 대상: %s\n한마디: %s"
                     % (product["name"], product["cat"], product["gist"],
                        " / ".join(product["features"]), product["howto"],
                        " / ".join(product["cautions"]),
                        ", ".join(product["pairs"]), product["target"], product["tip"]))
        specs = [s for s in _ASK_SPECS.get(product["name"], [])]
        if specs:
            # 공식 상품 페이지에서 확인한 규격·연령·섭취 문장 (추측 금지)
            parts.append("[공식 확인 스펙 · amway.co.kr]\n" + "\n".join(
                "- %s: %s" % (s["label"], s["text"]) for s in specs))
    if live and live.get("items"):
        rows = ["%s %s원" % (i["name"], format(i["price"], ",")) for i in live["items"][:5]]
        pv = live.get("pv") or {}
        extra = ""
        if pv.get("pv"):
            extra = " (첫 제품 PV %s / BV %s)" % (format(pv["pv"], ","),
                                                  format(pv["bv"] or 0, ","))
        parts.append("[실시간 조회] amway.co.kr %s 기준 — %s%s\n출처: %s"
                     % (live["checked"], ", ".join(rows), extra,
                        live["items"][0]["url"]))
    if topic:
        parts.append("[일반 안내] %s" % topic)
    if not parts:
        parts.append("[제품 정보] 특정 제품이 잡히지 않았습니다. 제품 목록: %s"
                     % ", ".join(p["name"] for p in _ASK_PRODUCTS))
    return "\n\n".join(parts)


@app.route("/api/ask", methods=["POST"])
def api_ask():
    data = body()
    question = clean_text(data.get("question"), 500)
    if not question:
        return err("질문을 입력해주세요.")
    history = []
    for turn in (data.get("history") or [])[-_ASK_HISTORY:]:
        if isinstance(turn, dict):
            history.append({"q": _ask_clean(turn.get("q"), 300),
                            "a": _ask_clean(turn.get("a"), 1200),
                            "product": _ask_clean(turn.get("product"), 40),
                            "concern": _ask_clean(turn.get("concern"), 20)})

    products = _ask_match_all(question)
    product = products[0] if products else None
    intents = _ask_intents(question)

    # 제품 이름을 짚은 질문은 그 제품 상담 그대로. 몸·부위 낱말(눈·피부·장…)로만
    # 걸렸거나 아무 제품도 안 걸렸으면 고민 컨설팅으로 본다.
    consult = None
    if product is None or _ask_soft_only(question, product):
        consult = _ask_consult_match(question)
    if consult is not None:
        product, products = None, []
    topic = "" if (product or consult) else _ask_topic(question)

    # 후속 질문('그거 어떻게 먹어요?', '그럼 그거 가격은?')이면 앞 대화를 이어 받는다.
    # 제품을 짚은 대화였으면 그 제품이 먼저고, 고민 컨설팅 대화였으면 고민 주제를 잇는다.
    follow = len(question) <= 25 or any(w in question for w in _ASK_FOLLOW)
    if consult is None and product is None and follow:
        product = _ask_history_product(history)
        if product:
            products = [product]
            intents = intents or {"howto"}
    if consult is None and product is None and follow:
        consult = _ask_consult_history(history)
        if consult is not None:
            products = []

    live, lives = None, []
    # 제품이 잠힐 때만 그 제품명으로 조회한다. 제품을 모를 때는 질문 전체를 검색어로
    # 던지면 amway.co.kr 이 상관없는 제품을 잔뜩 돌려줘 답이 엉뚱해졌다 —
    # 그래서 가격을 묻는 짧은 질문에서 '제품명처럼 보이는 말'만골라 조회한다.
    term = product["search"] if product else (
        _ask_search_term(question)
        if ("price" in intents or "가격" in question or "얼마" in question) else "")
    if consult is not None:
        lives = _ask_consult_live(consult, question)
    elif term and not os.environ.get("WEZEST_LIVE_LOOKUP") == "0":
        try:
            live = _ask_live_search(term)
            if live and live.get("items"):
                live["pv_url"] = live["items"][0]["url"]
            elif live:
                live = None
        except Exception:
            traceback.print_exc()
            live = None

    context = (_ask_consult_context(consult, lives) if consult is not None
               else _ask_context(products, live, topic))
    engine, answer = _ask_llm(question, history, context)
    if not answer:
        if consult is not None:
            answer = _ask_consult_answer(consult, lives, question)
        else:
            answer = _ask_local(question, products, live, history, intents)
            if product is None:
                # 내장 컨설팅에 없는 고민 — 실시간 검색으로 찾아 보고, 없으면 솔직히 말한다
                extra = _ask_concern_answer(question)
                if extra:
                    answer = extra
        engine = "local"
    if consult is not None:
        sources = []
        for _n, found in lives:
            for item in found["items"][:2]:
                sources.append({"name": item["name"], "url": item["url"]})
    else:
        sources = [{"name": i["name"], "url": i["url"]}
                   for i in (live or {}).get("items", [])[:3]]
    return jsonify({"ok": True, "answer": answer, "engine": engine,
                    "llm_available": bool(_ask_llm_configured()),
                    "product": product["name"] if product else "",
                    "concern": consult["key"] if consult is not None else "",
                    "sources": sources,
                    "live": bool(live or lives)})


# ---------------------------------------------------------------- 존 함께할시간·인증샷 (기존 라운지 G 기능)
ZONE_IDS = {"wish_tree", "ride", "derma", "cafe", "queen", "sofa",
            "book", "audio", "reflexer", "promo", "shelf", "soop",
            "album", "board", "event", "pv", "explain", "trust",
            "consult", "consumer", "mind", "product"}
# 알림 문구에 쓰는 존 이름 — 화면(index.html)의 약속 칩과 같은 말로.
ZONE_LABELS = {"wish_tree": "🎄 소원 트리", "ride": "🚴 라이드", "derma": "✨ 더마 케어",
               "cafe": "☕ 것모닝 카페", "queen": "🍳 퀸쿡", "sofa": "🛋️ 라운지 소파",
               "book": "📚 책읽기", "audio": "🎧 음원듣기", "reflexer": "🦶 리플렉서",
               "promo": "📣 프로모션", "shelf": "🤖 제품 상담", "soop": "🎥 SOOP 미팅",
               "album": "📸 사진첩", "board": "📺 전광판", "event": "👑 이벤트",
               "pv": "📊 사업현황", "explain": "📈 사업 설명", "trust": "💛 신뢰 쌓기",
               "consult": "💬 상담", "consumer": "🤝 소비자 관리", "mind": "🌿 마음 나눔",
               "product": "✨ 빅제품 진열"}


def _zone_coin(conn, name, zone):
    """존 인증샷 — 하루·존당 +20 한 번."""
    return award_coins(conn, name, today_str(), "zone:" + zone, 20)


def _join_reason(sid):
    """약속 하나에 붙는 코인 사유 — 약속마다 따로 세므로 같은 날 여러 약속은 각각 1개."""
    return "join:%d" % int(sid)


def _join_coin(conn, name, sid):
    """약속 '같이하기'는 코인 1개만 준다(같은 약속을 다시 눌러도 1개)."""
    return award_coins(conn, name, today_str(), _join_reason(sid), 1)


def _unjoin_coin(conn, name, sid):
    """같이하기를 취소하면 그때 준 코인 1개를 도로 뺀다(잔액 0 미만 금지).

    같은 날 취소하면 그날 기록을, 날이 바뀌었으면 가장 최근 기록을 회수한다.
    회수액(음수) 또는 0 을 돌려준다.
    """
    reason = _join_reason(sid)
    row = conn.one(
        "SELECT amount, day FROM w3d_coin_log WHERE name=? AND day=? AND reason=?",
        (name, today_str(), reason))
    if not row:
        row = conn.one(
            "SELECT amount, day FROM w3d_coin_log WHERE name=? AND reason=?"
            " ORDER BY created_at DESC LIMIT 1", (name, reason))
    if not row:
        return 0
    return revoke_coins(conn, name, row["day"], reason)


def _session_dict_from(row, joins):
    return {"id": int(row["id"]), "zone": row["zone"], "name": row["name"],
            "time": row["time_text"], "title": row["title"],
            "joins": joins, "join_count": len(joins), "ts": row["ts"]}


def _zone_sessions(conn, rows):
    """약속 여러 개 + 참여자 명단.  예전에는 약속마다 참여자를 따로 읽어
    N+1(약속 30개면 31문장)이었다 → 지금은 문장 2개."""
    if not rows:
        return []
    ids = [int(r["id"]) for r in rows]
    marks = ",".join("?" for _ in ids)
    joins = {}
    for j in conn.all(
            "SELECT session_id, name FROM w3d_zone_joins WHERE session_id IN ("
            + marks + ") ORDER BY ts", tuple(ids)):
        joins.setdefault(int(j["session_id"]), []).append(j["name"])
    return [_session_dict_from(r, joins.get(int(r["id"]), [])) for r in rows]


def _session_dict(conn, row):
    """약속 하나(쓰기 응답용) — 그 약속의 참여자만 읽는다."""
    joins = [r["name"] for r in conn.all(
        "SELECT name FROM w3d_zone_joins WHERE session_id=? ORDER BY ts",
        (row["id"],))]
    return _session_dict_from(row, joins)


@app.route("/api/zones")
def api_zones():
    zone = request.args.get("zone", "")
    month = month_str()

    def build_all():
        with db() as conn:
            return _zone_sessions(conn, conn.all(
                "SELECT * FROM w3d_zone_sessions ORDER BY id DESC LIMIT 60"))

    def build_zone():
        with db() as conn:
            sessions = _zone_sessions(conn, conn.all(
                "SELECT * FROM w3d_zone_sessions WHERE zone=?"
                " ORDER BY id DESC LIMIT 30", (zone,)))
            photos = [{"id": int(r["id"]), "name": r["name"],
                       "photo": r["photo"], "caption": r["caption"],
                       "ts": r["ts"]} for r in conn.all(
                "SELECT * FROM w3d_zone_photos WHERE zone=? AND month=?"
                " ORDER BY id DESC LIMIT 6", (zone, month))]
            count = conn.one(
                "SELECT COUNT(*) AS c FROM w3d_zone_photos"
                " WHERE zone=? AND month=?", (zone, month))
        return {"ok": True, "zone": zone, "sessions": sessions,
                "photos": photos, "photo_count": int(count["c"])}

    if zone == "all":
        return jsonify({"ok": True, "zone": "all",
                        "sessions": memo_read(TAG_ZONES, ("all", month), 12,
                                         build_all)})
    if zone:
        if zone not in ZONE_IDS:
            return err("알 수 없는 존이에요.", 404)
        return jsonify(memo_read(TAG_ZONES, (zone, month), 12, build_zone))
    board = board_cached()
    if board is None:
        with db() as conn:
            board = build_board(conn)
    return jsonify({"ok": True, "board": board})


@app.route("/api/zone_session", methods=["POST"])
def api_zone_session():
    data = body()
    name = clean_name(data.get("name"))
    zone = data.get("zone")
    time_text = clean_text(data.get("time"), 20)
    title = clean_text(data.get("title"), 40)
    if not name:
        return err("이름을 입력해주세요.")
    if zone not in ZONE_IDS:
        return err("알 수 없는 존이에요.", 404)
    if not time_text or not title:
        return err("시간과 한마디를 적어주세요.")
    with db() as conn:
        ensure_profile(conn, name)
        sid = conn.insert_id(
            "INSERT INTO w3d_zone_sessions(zone, name, time_text, title,"
            " day, month, ts) VALUES(?,?,?,?,?,?,?)",
            (zone, name, time_text, title, today_str(), month_str(),
             ts_str()))
        row = conn.one("SELECT * FROM w3d_zone_sessions WHERE id=?", (sid,))
        result = {"ok": True, "session": _session_dict(conn, row)}
    cache_drop(TAG_ZONES, TAG_AWARDS)
    # 새 약속이 올라오면 다른 파트너 기기로도 알림을 보낸다(올린 본인 기기는 빼고).
    # 라운지 안에 있는 사람은 화면 배너+알림음으로도 받는다(index.html).
    try:
        push_service.notify_message(
            name, "📅 %s님이 약속을 만들었어요" % name,
            "%s · %s · %s" % (ZONE_LABELS.get(zone, zone), time_text, title),
            tag="w3d-promise")
    except Exception:
        traceback.print_exc()
    return jsonify(result)


@app.route("/api/zone_session_edit", methods=["POST"])
def api_zone_session_edit():
    data = body()
    name = clean_name(data.get("name"))
    sid = data.get("id")
    time_text = clean_text(data.get("time"), 20)
    title = clean_text(data.get("title"), 40)
    if not name or not isinstance(sid, int):
        return err("요청이 올바르지 않아요.")
    if not time_text or not title:
        return err("시간과 한마디를 적어주세요.")
    with db() as conn:
        row = conn.one("SELECT * FROM w3d_zone_sessions WHERE id=?", (sid,))
        if not row:
            return err("약속을 찾을 수 없어요.", 404)
        if row["name"] != name:
            return err("내 약속만 고칠 수 있어요.", 403)
        conn.execute(
            "UPDATE w3d_zone_sessions SET time_text=?, title=? WHERE id=?",
            (time_text, title, sid))
        row = conn.one("SELECT * FROM w3d_zone_sessions WHERE id=?", (sid,))
        result = {"ok": True, "session": _session_dict(conn, row)}
    cache_drop(TAG_ZONES)
    return jsonify(result)


@app.route("/api/zone_session_delete", methods=["POST"])
def api_zone_session_delete():
    data = body()
    name = clean_name(data.get("name"))
    sid = data.get("id")
    if not name or not isinstance(sid, int):
        return err("요청이 올바르지 않아요.")
    with db() as conn:
        row = conn.one("SELECT * FROM w3d_zone_sessions WHERE id=?", (sid,))
        if not row:
            return err("약속을 찾을 수 없어요.", 404)
        # 올라온 약속은 팀원 누구든 지울 수 있다 — 함께 쓰는 게시판이라
        # 지난 약속·테스트로 올린 약속을 정리할 수 있어야 한다.
        # (고치기는 연 약속을 올린 사람만 — zone_session_edit 참고)
        conn.execute("DELETE FROM w3d_zone_joins WHERE session_id=?", (sid,))
        conn.execute("DELETE FROM w3d_zone_sessions WHERE id=?", (sid,))
    cache_drop(TAG_ZONES, TAG_AWARDS)
    return jsonify({"ok": True})


@app.route("/api/zone_join", methods=["POST"])
def api_zone_join():
    data = body()
    name = clean_name(data.get("name"))
    sid = data.get("id")
    if not name or not isinstance(sid, int):
        return err("요청이 올바르지 않아요.")
    with db() as conn:
        ensure_profile(conn, name)
        row = conn.one("SELECT * FROM w3d_zone_sessions WHERE id=?", (sid,))
        if not row:
            return err("약속을 찾을 수 없어요.", 404)
        joined = conn.one(
            "SELECT name FROM w3d_zone_joins WHERE session_id=? AND name=?",
            (sid, name))
        earned = 0
        if joined:
            conn.execute(
                "DELETE FROM w3d_zone_joins WHERE session_id=? AND name=?",
                (sid, name))
            now_joined = False
            # 같이하기를 취소하면 지급했던 1개를 다시 뺀다(음수 방지).
            earned = _unjoin_coin(conn, name, sid)
        else:
            count = conn.one(
                "SELECT COUNT(*) AS c FROM w3d_zone_joins WHERE session_id=?",
                (sid,))
            if int(count["c"]) >= 30:
                return err("참여자가 가득 찼어요.")
            conn.execute(
                "INSERT INTO w3d_zone_joins(session_id, name, day, ts)"
                " VALUES(?,?,?,?)", (sid, name, today_str(), ts_str()))
            now_joined = True
            # 약속 같이하기는 코인 1개만 — 인증샷(+20)과 따로 센다.
            earned = _join_coin(conn, name, sid)
        result = {"ok": True, "joined": now_joined, "earned": earned,
                  "coins": get_coins(conn, name),
                  "session": _session_dict(conn, row)}
    cache_drop(TAG_ZONES, TAG_AWARDS)
    return jsonify(result)


@app.route("/api/zone_photo", methods=["POST"])
def api_zone_photo():
    data = body()
    name = clean_name(data.get("name"))
    zone = data.get("zone")
    if not name:
        return err("이름을 입력해주세요.")
    if zone not in ZONE_IDS:
        return err("알 수 없는 존이에요.", 404)
    photo, photo_err = validate_photo(data.get("photo"), required=True)
    if photo_err:
        return err(photo_err)
    caption = clean_text(data.get("caption"), 40)
    if caption is None:
        return err("설명이 올바르지 않아요.")
    with db() as conn:
        ensure_profile(conn, name)
        pid = conn.insert_id(
            "INSERT INTO w3d_zone_photos(zone, name, photo, caption, day,"
            " month, ts) VALUES(?,?,?,?,?,?,?)",
            (zone, name, photo, caption, today_str(), month_str(),
             ts_str()))
        earned = _zone_coin(conn, name, zone)
        if zone == "cafe":
            conn.try_execute(
                "INSERT INTO w3d_goodmorning(name, day, ts) VALUES(?,?,?)",
                (name, today_str(), ts_str()))
        result = {"ok": True, "id": pid, "earned": earned,
                  "coins": get_coins(conn, name)}
    cache_drop(TAG_ZONES, TAG_AWARDS)
    return jsonify(result)


@app.route("/api/zone_photo_delete", methods=["POST"])
def api_zone_photo_delete():
    """것모닝(cafe) 인증사진 지우기 — 올린 사람만 지울 수 있다.

    사진을 올릴 때 그 날 것모닝 인증(+20 코인, w3d_goodmorning)이 함께 남으므로,
    그 날 같은 사람의 것모닝 사진이 하나도 남지 않으면 지급한 코인을 회수하고
    것모닝 인증 표시도 지운다. 다른 사진이 남아 있으면 그대로 둔다.
    """
    data = body()
    name = clean_name(data.get("name"))
    pid = data.get("id")
    if not name or isinstance(pid, bool) or not isinstance(pid, int):
        return err("요청이 올바르지 않아요.")
    with db() as conn:
        row = conn.one("SELECT * FROM w3d_zone_photos WHERE id=?", (pid,))
        if not row:
            return err("사진을 찾을 수 없어요.", 404)
        if row["zone"] != "cafe":
            return err("것모닝 인증사진만 지울 수 있어요.")
        if row["name"] != name:
            return err("내 사진만 지울 수 있어요.", 403)
        day = row["day"]
        conn.execute("DELETE FROM w3d_zone_photos WHERE id=?", (pid,))
        left = conn.one(
            "SELECT COUNT(*) AS c FROM w3d_zone_photos"
            " WHERE zone='cafe' AND name=? AND day=?", (name, day))
        earned = 0
        if not left or int(left["c"]) == 0:
            earned = revoke_coins(conn, name, day, "zone:cafe")
            conn.execute(
                "DELETE FROM w3d_goodmorning WHERE name=? AND day=?",
                (name, day))
        result = {"ok": True, "id": pid, "earned": earned,
                  "coins": get_coins(conn, name)}
    cache_drop(TAG_ZONES, TAG_AWARDS)
    return jsonify(result)


# ---------------------------------------------------------------- 소원 기도/수정, 후기 목록, 사진첩 수정
@app.route("/api/wish_pray", methods=["POST"])
def api_wish_pray():
    data = body()
    name = clean_name(data.get("name"))
    wid = data.get("id")
    if not name or not isinstance(wid, int):
        return err("요청이 올바르지 않아요.")
    with db() as conn:
        ensure_profile(conn, name)
        if not conn.one("SELECT id FROM w3d_wishes WHERE id=?", (wid,)):
            return err("소원을 찾을 수 없어요.", 404)
        cur = conn.one(
            "SELECT name FROM w3d_wish_prays WHERE wish_id=? AND name=?",
            (wid, name))
        earned = 0
        if cur:
            conn.execute(
                "DELETE FROM w3d_wish_prays WHERE wish_id=? AND name=?",
                (wid, name))
            praying = False
        else:
            conn.execute(
                "INSERT INTO w3d_wish_prays(wish_id, name, ts) VALUES(?,?,?)",
                (wid, name, ts_str()))
            praying = True
            earned = award_coins(conn, name, today_str(), "pray", 5)
        result = {"ok": True, "praying": praying, "earned": earned,
                  "coins": get_coins(conn, name),
                  "wishes": _wish_list(conn)}
    cache_drop(TAG_WISHES)
    return jsonify(result)


@app.route("/api/wish_edit", methods=["POST"])
def api_wish_edit():
    data = body()
    name = clean_name(data.get("name"))
    wid = data.get("id")
    text = clean_text(data.get("text"), 80)
    if not name or not isinstance(wid, int) or not text:
        return err("요청이 올바르지 않아요.")
    with db() as conn:
        row = conn.one("SELECT * FROM w3d_wishes WHERE id=?", (wid,))
        if not row:
            return err("소원을 찾을 수 없어요.", 404)
        if row["name"] != name:
            return err("내 소원만 고칠 수 있어요.", 403)
        conn.execute("UPDATE w3d_wishes SET text=? WHERE id=?", (text, wid))
    cache_drop(TAG_WISHES)
    return jsonify({"ok": True})


@app.route("/api/wish_delete", methods=["POST"])
def api_wish_delete():
    data = body()
    name = clean_name(data.get("name"))
    wid = data.get("id")
    if not name or not isinstance(wid, int):
        return err("요청이 올바르지 않아요.")
    with db() as conn:
        row = conn.one("SELECT * FROM w3d_wishes WHERE id=?", (wid,))
        if not row:
            return err("소원을 찾을 수 없어요.", 404)
        if row["name"] != name:
            return err("내 소원만 지울 수 있어요.", 403)
        conn.execute("DELETE FROM w3d_wish_prays WHERE wish_id=?", (wid,))
        conn.execute("DELETE FROM w3d_wishes WHERE id=?", (wid,))
    cache_drop(TAG_WISHES)
    return jsonify({"ok": True})


@app.route("/api/reviews")
def api_reviews():
    day = today_str()

    def build():
        with db() as conn:
            rows = conn.all(
                "SELECT * FROM w3d_reviews ORDER BY id DESC LIMIT 60")
            reviews = [{"id": int(r["id"]), "name": r["name"],
                        "text": r["text"], "day": r["day"], "ts": r["ts"]}
                       for r in rows]
            today_count = sum(1 for r in reviews if r["day"] == day)
        return {"reviews": reviews, "today_count": today_count}

    data = memo_read(TAG_REVIEWS, day, 15, build)
    return jsonify({"ok": True, "reviews": data["reviews"],
                    "today_count": data["today_count"]})


@app.route("/api/review_edit", methods=["POST"])
def api_review_edit():
    data = body()
    name = clean_name(data.get("name"))
    rid = data.get("id")
    text = clean_text(data.get("text"), 100)
    if not name or not isinstance(rid, int) or not text:
        return err("요청이 올바르지 않아요.")
    with db() as conn:
        row = conn.one("SELECT * FROM w3d_reviews WHERE id=?", (rid,))
        if not row:
            return err("후기를 찾을 수 없어요.", 404)
        if row["name"] != name:
            return err("내 후기만 고칠 수 있어요.", 403)
        conn.execute("UPDATE w3d_reviews SET text=? WHERE id=?", (text, rid))
    cache_drop(TAG_REVIEWS)
    return jsonify({"ok": True})


@app.route("/api/review_delete", methods=["POST"])
def api_review_delete():
    data = body()
    name = clean_name(data.get("name"))
    rid = data.get("id")
    if not name or not isinstance(rid, int):
        return err("요청이 올바르지 않아요.")
    with db() as conn:
        row = conn.one("SELECT * FROM w3d_reviews WHERE id=?", (rid,))
        if not row:
            return err("후기를 찾을 수 없어요.", 404)
        if row["name"] != name:
            return err("내 후기만 지울 수 있어요.", 403)
        conn.execute("DELETE FROM w3d_reviews WHERE id=?", (rid,))
    cache_drop(TAG_REVIEWS)
    return jsonify({"ok": True})


@app.route("/api/album_edit", methods=["POST"])
def api_album_edit():
    data = body()
    name = clean_name(data.get("name"))
    pid = data.get("id")
    caption = clean_text(data.get("caption"), 40)
    if not name or not isinstance(pid, int) or caption is None:
        return err("요청이 올바르지 않아요.")
    with db() as conn:
        row = conn.one("SELECT * FROM w3d_album WHERE id=?", (pid,))
        if not row:
            return err("사진을 찾을 수 없어요.", 404)
        if row["name"] != name:
            return err("내 사진만 고칠 수 있어요.", 403)
        conn.execute("UPDATE w3d_album SET caption=? WHERE id=?",
                     (caption, pid))
    cache_drop(TAG_ALBUM)
    return jsonify({"ok": True})


@app.route("/api/album_delete", methods=["POST"])
def api_album_delete():
    data = body()
    name = clean_name(data.get("name"))
    pid = data.get("id")
    if not name or not isinstance(pid, int):
        return err("요청이 올바르지 않아요.")
    with db() as conn:
        row = conn.one("SELECT * FROM w3d_album WHERE id=?", (pid,))
        if not row:
            return err("사진을 찾을 수 없어요.", 404)
        if row["name"] != name:
            return err("내 사진만 지울 수 있어요.", 403)
        conn.execute("DELETE FROM w3d_album WHERE id=?", (pid,))
    cache_drop(TAG_ALBUM)
    return jsonify({"ok": True})


# ---------------------------------------------------------------- 도장 메모·프로모션·명예의 단상
@app.route("/api/item_memo", methods=["GET", "POST"])
def api_item_memo():
    if request.method == "GET":
        name = clean_name(request.args.get("name"))
        if not name:
            return err("이름을 입력해주세요.")
        day = today_str()

        def build():
            with db() as conn:
                rows = conn.all(
                    "SELECT item, memo FROM w3d_item_memos"
                    " WHERE name=? AND day=?", (name, day))
            return {r["item"]: r["memo"] for r in rows}

        return jsonify({"ok": True, "memos": memo_read(TAG_MEMO, (name, day), 20,
                                                 build)})
    data = body()
    name = clean_name(data.get("name"))
    item = data.get("item")
    memo_text = clean_text(data.get("memo"), 60)
    if not name or item not in ITEM_IDS or memo_text is None:
        return err("요청이 올바르지 않아요.")
    with db() as conn:
        ensure_profile(conn, name)
        if memo_text:
            conn.execute(
                "INSERT INTO w3d_item_memos(name, day, item, memo, ts)"
                " VALUES(?,?,?,?,?) ON CONFLICT(name, day, item)"
                " DO UPDATE SET memo=excluded.memo, ts=excluded.ts",
                (name, today_str(), item, memo_text, ts_str()))
        else:
            conn.execute(
                "DELETE FROM w3d_item_memos WHERE name=? AND day=? AND item=?",
                (name, today_str(), item))
    cache_drop(TAG_MEMO)
    return jsonify({"ok": True})


PROMOTIONS = [
    {"icon": "🌿", "color": "#7ba05b", "title": "이뮤니티 에키네시아",
     "badge": "12/3부터", "price": "168,000원", "pv": "85,840 PV",
     "desc": "환절기 컨디션 관리로 가장 많이 찾는 기본템",
     "period": "12월 3일 ~ 판매 종료까지",
     "tip": "재고가 빨리 빠져요. 오전 9시 이후에 주문하는 게 안전해요."},
    {"icon": "💙", "color": "#5b8dd9", "title": "CORE 프로모션",
     "badge": "12/15 09:00", "price": "102,140 ~ 119,390 PV", "pv": "세트별 상이",
     "desc": "새해 컨디션 시즌, 가장 기다리는 CORE 세트",
     "period": "12월 15일 09:00 ~",
     "tip": "오픈 시간에 맞춰 미리 담아 두면 좋아요."},
    {"icon": "🏅", "color": "#d9a441", "title": "CORE 챌린지",
     "badge": "12/15 ~ 1/4", "price": "스포츠타월 증정", "pv": "",
     "desc": "CORE를 구매한 팀원에게 스포츠타월을 드려요",
     "period": "12월 15일 ~ 1월 4일",
     "tip": "CORE 프로모션과 같이 보면 좋아요."},
    {"icon": "🌀", "color": "#6aa6b8", "title": "환승에어 필터",
     "badge": "상시", "price": "엣모스피어 334,000원 · 스카이 349,000원 · 블루 220,000원",
     "pv": "엣모스피어 153,200 PV · 스카이 160,900 PV",
     "desc": "쓰던 공기청정기를 암웨이 필터로 바꾸는 혜택",
     "period": "12월 상시",
     "tip": "기존 청정기 고객님께 먼저 안내해 보세요."},
    {"icon": "✈️", "color": "#8a7bd8", "title": "고! 삿포로 신규 ABO 프로모션 (ABC Only)",
     "badge": "12/1 ~ 12/31", "price": "", "pv": "",
     "desc": "신규 ABO 대상(ABC 전용), 2027 삿포로 비전트립과 연계된 프로모션",
     "period": "2026년 12월 1일 ~ 12월 31일",
     "tip": "대상·조건은 공식 프로모션 페이지에서 확인하세요."},
    {"icon": "💳", "color": "#c97b8a", "title": "암웨이 현대카드 12월 연회비 이벤트",
     "badge": "12/1 ~ 12/31", "price": "", "pv": "",
     "desc": "암웨이 현대카드 회원 대상 연회비 이벤트",
     "period": "12월 1일 ~ 12월 31일",
     "tip": "대상·조건은 공식 프로모션 페이지에서 확인하세요."},
    {"icon": "🎁", "color": "#7ba05b", "title": "원포원 더 좋은 생활 프로모션",
     "badge": "11/3부터", "price": "", "pv": "",
     "desc": "원포원(1+1) 형식의 생활용품 프로모션, 대상 제품은 공식 페이지에서 확인",
     "period": "11월 3일 오전 9시 ~ 한정수량",
     "tip": "한정수량은 조기 소진될 수 있어요."},
    {"icon": "🥬", "color": "#b85c4a", "title": "종가 김치 프로모션",
     "badge": "11/1 ~ 12/31", "price": "", "pv": "",
     "desc": "종가 김치 제품 프로모션",
     "period": "11월 1일 ~ 12월 31일",
     "tip": "대상·조건은 공식 프로모션 페이지에서 확인하세요."},
    {"icon": "🌱", "color": "#6a9a6a", "title": "밀크씨슬 이엑스 프로모션",
     "badge": "11/4부터", "price": "", "pv": "",
     "desc": "밀크씨슬 이엑스 제품 프로모션, 한정수량",
     "period": "11월 4일 오전 9시 ~ 한정수량",
     "tip": "한정수량은 조기 소진될 수 있어요."},
    {"icon": "💧", "color": "#5b9bd9", "title": "옵티미스트 안심촉촉 프로모션",
     "badge": "11/2 ~ 12/31", "price": "", "pv": "",
     "desc": "옵티미스트 가습기 관련 프로모션",
     "period": "11월 2일 ~ 12월 31일",
     "tip": "대상·조건은 공식 프로모션 페이지에서 확인하세요."},
]
PROMO_URL = "https://api.amway.co.kr/notifications/promotion"
_promo_cache = {"ts": 0.0, "tried": 0.0, "items": None, "updated": ""}


def _fetch_promotions():
    """한국암웨이 공개 프로모션 목록을 가져와 파싱한다(6시간 캐시).

    가져오기가 실패해도 10분 동안은 다시 시도하지 않는다.  (예전에는 실패하면
    캐시가 비어 있어서 요청마다 외부 페이지를 다시 받았고, 그게 최대 8초씩
    스레드를 붙잡았다.)
    """
    now_ts = time.time()
    if _promo_cache["items"] and now_ts - _promo_cache["ts"] < 6 * 3600:
        return _promo_cache["items"], _promo_cache["updated"]
    if now_ts - _promo_cache["tried"] < 600:
        return None, ""
    _promo_cache["tried"] = now_ts
    try:
        req = urllib.request.Request(
            PROMO_URL, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/126.0 Safari/537.36",
                 "Accept": "text/html,application/xhtml+xml",
                 "Accept-Language": "ko-KR,ko;q=0.9"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            html = resp.read().decode("utf-8", "ignore")
        text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html,
                      flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", "\n", text)
        text = re.sub(r"&nbsp;|&amp;", " ", text)
        items = []
        for line in text.splitlines():
            line = re.sub(r"\s+", " ", line).strip()
            m = re.match(r"^\[[^\]]+\]\s*(.+?)\s*기간\s*:\s*(.+)$", line)
            if m and len(m.group(1)) > 2:
                items.append({"title": m.group(1).strip(),
                              "period": m.group(2).strip(),
                              "badge": m.group(2).strip()[:18],
                              "desc": "대상·혜택 상세 조건은 공식 프로모션 페이지에서 확인하세요",
                              "tip": "기간 안에 공식 사이트·앱에서 대상·조건을 확인하고 주문하세요."})
        # 중복 제거
        seen, uniq = set(), []
        for it in items:
            if it["title"] not in seen:
                seen.add(it["title"])
                uniq.append(it)
        if uniq:
            _promo_cache.update(
                ts=now_ts, items=uniq[:12],
                updated=now_seoul().strftime("%Y-%m-%d %H:%M"))
            return _promo_cache["items"], _promo_cache["updated"]
    except Exception:
        pass
    return None, ""


_PROMO_RUNNING = [False]


def _promo_refresh_async():
    """프로모션 목록을 **뒤에서** 새로 받아 온다 (게시판 열기를 막지 않는다)."""
    if _PROMO_RUNNING[0]:
        return
    if time.time() - _promo_cache["tried"] < 600:      # 최근 시도(실패 포함) → 쉼
        return
    _PROMO_RUNNING[0] = True

    def work():
        try:
            _fetch_promotions()
        except Exception:
            pass
        finally:
            _PROMO_RUNNING[0] = False

    threading.Thread(target=work, daemon=True).start()


@app.route("/api/promotions")
def api_promotions():
    """프로모션 게시판 — **기다리지 않고** 지금 있는 목록을 바로 준다.

    한국암웨이 페이지를 읽어 오는 데 최대 8초가 걸릴 수 있어서, 예전에는 캐시가
    빈 채로 열린 첫 요청이 그만큼 붙잡혔다.  지금은 내장 목록(또는 예전 캐시)을
    즉시 돌려주고, 새 목록은 뒤에서 받아 다음에 열 때 보여 준다.
    """
    now = now_seoul()
    items = _promo_cache["items"]
    updated = _promo_cache["updated"]
    if not items or time.time() - _promo_cache["ts"] >= 6 * 3600:
        _promo_refresh_async()
    live = items is not None
    if not items:
        items = [dict(x) for x in PROMOTIONS]
        updated = "2026-12-11"
    return jsonify({"ok": True, "month_label": "%d월" % now.month,
                    "items": items, "live": live, "updated": updated,
                    "url": PROMO_URL,
                    "note": "한국암웨이 공식 프로모션 페이지에서 "
                            "자동으로 가져와요. 가격·PV·기간은 암웨이 "
                            "사이트 공지에서 한 번 더 확인해 주세요."})


def _award_scores(conn, month):
    names = [r["name"] for r in conn.all("SELECT name FROM w3d_profiles")]
    scores = {n: {"name": n, "core": 0, "sessions": 0, "joins": 0,
                  "photos": 0, "comments": 0, "reactions": 0}
              for n in names}

    def bump(name, key):
        if name in scores:
            scores[name][key] += 1

    # 항목마다 따로 질의하던 것을 한 문장으로 모은다 (왕복 6번 → 1번).
    day_like = month + "-%"
    for r in conn.all(
            "SELECT 'core' AS kind, name FROM w3d_checks WHERE day LIKE ?"
            " UNION ALL SELECT 'sessions', name FROM w3d_zone_sessions WHERE month=?"
            " UNION ALL SELECT 'joins', name FROM w3d_zone_joins WHERE day LIKE ?"
            " UNION ALL SELECT 'photos', name FROM w3d_zone_photos WHERE month=?"
            " UNION ALL SELECT 'comments', name FROM w3d_reviews WHERE day LIKE ?"
            " UNION ALL SELECT 'reactions', p.name FROM w3d_feed_likes l"
            " JOIN w3d_feed_posts p ON p.id=l.post_id WHERE p.month=?",
            (day_like, month, day_like, month, day_like, month)):
        bump(r["name"], r["kind"])
    cheer_rows = conn.all(
        "SELECT to_name, COUNT(*) AS c FROM w3d_cheers WHERE month=?"
        " GROUP BY to_name", (month,))
    cheer_by = {r["to_name"]: int(r["c"]) for r in cheer_rows}
    out = []
    for s in scores.values():
        s["score"] = (s["core"] * 2 + s["sessions"] * 5 + s["joins"] * 3
                      + s["photos"] * 3 + s["comments"] * 2
                      + s["reactions"])
        s["cheers"] = cheer_by.get(s["name"], 0)
        out.append(s)
    out.sort(key=lambda s: (-s["score"], s["name"]))
    return out


@app.route("/api/awards")
def api_awards():
    name = clean_name(request.args.get("name")) or ""
    month = month_str()

    def build():
        with db() as conn:
            scores = _award_scores(conn, month)
            my_cheers = [r["to_name"] for r in conn.all(
                "SELECT to_name FROM w3d_cheers WHERE month=? AND from_name=?",
                (month, name))] if name else []
        return {"ok": True, "month": month, "scores": scores,
                "my_cheers": my_cheers}

    return jsonify(memo_read(TAG_AWARDS, (month, name), 12, build))


@app.route("/api/cheer", methods=["POST"])
def api_cheer():
    data = body()
    name = clean_name(data.get("name"))
    to_name = clean_name(data.get("to"))
    if not name or not to_name:
        return err("요청이 올바르지 않아요.")
    if name == to_name:
        return err("자기 자신은 축하할 수 없어요.")
    month = month_str()
    with db() as conn:
        ensure_profile(conn, name)
        cur = conn.one(
            "SELECT to_name FROM w3d_cheers WHERE month=? AND from_name=?"
            " AND to_name=?", (month, name, to_name))
        if cur:
            conn.execute(
                "DELETE FROM w3d_cheers WHERE month=? AND from_name=?"
                " AND to_name=?", (month, name, to_name))
            cheering = False
        else:
            conn.execute(
                "INSERT INTO w3d_cheers(month, from_name, to_name, ts)"
                " VALUES(?,?,?,?)", (month, name, to_name, ts_str()))
            cheering = True
        scores = _award_scores(conn, month)
    cache_drop(TAG_AWARDS)
    return jsonify({"ok": True, "cheering": cheering, "scores": scores})


# ---------------------------------------------------------------- 웹푸시 알림
# push_service.py 에 /api/push/* 라우트를 붙이고, 이 앱의 db()·이름 정리·
# 서울 시간 함수를 넘겨 준다. (테이블은 위 _SCHEMA 에서 wezest3d 스키마에 만든다)
push_service.install(db, clean_name, now_seoul)
push_service.register(app)
# 📅 서버가 깨어 있는 동안은 스스로 아침 8시·밤 10시 정기 알림을 보낸다.
#    (Render 무료 플랜이 잠들면 못 깨므로, 바같 정기 실행이 /api/push/daily_tick 을
#     불러 주는 것이 주 경로다. 둘이 겹쳐도 w3d_push_daily_log 가 하루 한 번으로 막는다.)
if os.environ.get("WEZEST3D_NO_DAILY") != "1":
    push_service.start_daily_thread()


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


_LAST_ERROR = ""


@app.errorhandler(500)
def server_error(_e):
    global _LAST_ERROR
    exc = getattr(_e, "original_exception", None) or _e
    msg = re.sub(r"postgres(?:ql)?://\S+", "[주소 가림]", str(exc))
    msg = re.sub(r"password[^\s]*", "password=[가림]", msg, flags=re.I)
    _LAST_ERROR = "%s %s: %s" % (request.path, exc.__class__.__name__, msg[:250])
    print("[wezest-3d] 500 %s" % _LAST_ERROR)
    return err("서버 오류가 발생했어요. 잠시 후 다시 시도해주세요.", 500)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
