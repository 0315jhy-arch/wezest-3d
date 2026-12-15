"""웹푸시(Web Push) 알림 — VAPID 키 자동 생성, 구독 보관, 알림 발송.

wezest-10core 쪽에 이미 돌아가는 구조(push_service.py)를 이 앱(WEZEST 3D
라운지)의 DB 계층과 신원 방식에 맞춘 것.

이 앱에 맞춘 점
  · 표는 wezest-10core 와 같은 Neon DB(public 스키마)를 함께 쓸 수 있어서 이름을
    모두 `w3d_` 로 시작하게 지었다 (w3d_push_subscriptions · w3d_push_settings).
    10코어의 동명 표와 부딪히지 않아 CREATE TABLE 이 기존 표를 지나칠 일이 없다.
  · 신원은 이 앱처럼 '이름'(profiles.name)이다.  비밀번호가 없는 앱이라
    구독도 이름으로 묶는다.
  · 다른 참가자가 라운지에 '새로 들어온' 순간에만 알린다.  하트비트는 0.2~0.5초마다
    오므로, 직전 신호와의 간격이 ENTRY_ABSENT 보다 벌어졌을 때(끊겼다가 다시 접속)
    만 입장으로 보고, 같은 사람은 NOTIFY_COOLDOWN 안에 한 번만 알린다.
    퇴장 신호(sendBeacon)가 오면 그 시각을 기억해 두어, 짧은 새로고침은 조용히 넘기고
    실제로 자리를 비웠다 돌아온 입장은 놓치지 않는다.
  · 매일 아침 8시(것모닝 인증)·밤 10시(10코어·코인) 정기 알림.  w3d_push_daily_log
    에 (날짜, 시간대)를 한 번만 적어 두어, 서버 안의 스레드와 바깥에서 부르는
    /api/push/daily_tick 이 겹쳐도 두 번 보내지 않는다.

하는 일
  · VAPID 키(ECDSA P-256)를 처음 쓸 때 만들어 w3d_push_settings 에 저장하고,
    그다음부터는 그 키를 계속 쓴다. (Render 환경변수를 따로 넣지 않아도 된다.)
  · 브라우저 구독(endpoint·p256dh·auth)을 w3d_push_subscriptions 에 보관한다.
  · 새 소식이 생기면 구독한 '다른' 기기로 백그라운드 스레드에서 알림을 보낸다.
  · 만료된 구독(404·410 Gone)은 DB 에서 지운다.
"""

import base64
import hmac
import json
import os
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone

import w3d_schema

KST = timezone(timedelta(hours=9))

try:                                        # VAPID 키를 만들려면 필요하다
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    HAVE_CRYPTO = True
except Exception:                           # 없어도 나머지 앱은 그대로 돈다
    ec = None
    serialization = None
    HAVE_CRYPTO = False

try:                                        # 실제 발송 라이브러리
    from pywebpush import WebPushException, webpush
    HAVE_WEBPUSH = True
except Exception:
    webpush = None
    WebPushException = Exception
    HAVE_WEBPUSH = False


# ------------------------------------------------------------ 붙이는 자리
# app.py 가 자기 함수들을 넘겨 준다 (순환 import 를 피하려고).
_DEPS = {"db": None, "clean_name": None, "now": None,
         # Render 처럼 밖에서 정해 주는 값이 있으면 그대로 쓴다 (없으면 서버가 스스로 만든다).
         "public_key": os.environ.get("VAPID_PUBLIC_KEY", ""),
         "private_key": os.environ.get("VAPID_PRIVATE_KEY", ""),
         "claims_sub": os.environ.get("VAPID_CLAIMS_SUB", "")}


def install(db, clean_name, now):
    """app.py 의 db() · clean_name() · now_seoul() 을 기억해 둔다."""
    _DEPS.update(db=db, clean_name=clean_name, now=now)


def _now():
    fn = _DEPS.get("now")
    return fn() if fn else datetime.now(KST)


def _iso():
    return _now().isoformat(timespec="seconds")


def configured():
    """알림을 보낼 준비가 됐는지 (라이브러리 + 키를 만들 수 있는지).

    WEZEST3D_NO_PUSH=1 이면 알림을 아예 보내지 않는다 — 화면·응답 속도만
    재는 점검(bench)에서 발송 스레드가 끼어들지 않게 하는 스위치다.
    """
    if os.environ.get("WEZEST3D_NO_PUSH") == "1":
        return False
    return HAVE_WEBPUSH and HAVE_CRYPTO


def _tbl(conn, table):
    """표 이름 — app.py 와 같은 `w3d_` 접두를 쓴다."""
    return w3d_schema.name(conn, table)


# ------------------------------------------------------------------ 테이블
_DDL = [
    ("push_subscriptions",
     "CREATE TABLE IF NOT EXISTS {t}("
     " name TEXT NOT NULL, endpoint TEXT PRIMARY KEY,"
     " p256dh TEXT NOT NULL DEFAULT '', auth TEXT NOT NULL DEFAULT '',"
     " ua TEXT NOT NULL DEFAULT '',"
     " created_at TEXT NOT NULL, seen_at TEXT NOT NULL DEFAULT '')", "name"),
    ("push_settings",
     "CREATE TABLE IF NOT EXISTS {t}("
     " key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '')", None),
    # 📅 정기 알림 발송 이력 — (날짜, 시간대) 하나에 한 번만.  서버 스레드와
    #    바깥에서 부르는 /api/push/daily_tick 이 겹쳐도 두 번 보내지 않는다.
    ("push_daily_log",
     "CREATE TABLE IF NOT EXISTS {t}("
     " day TEXT NOT NULL, slot TEXT NOT NULL,"
     " sent_at TEXT NOT NULL DEFAULT '',"
     " sent INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0,"
     " PRIMARY KEY(day, slot))", None),
]

_READY = set()          # 이미 확인한 DB 종류
_LOCK = threading.Lock()


def ensure_tables(conn):
    """이 앱만 쓰는 표가 없으면 만든다 (DB 종류마다 프로세스에서 한 번).

    app.py 의 _init_schema 가 시작할 때 이미 만들어 두지만, 이미 떠 있던
    프로세스나 새 스키마에서도 안전하게 쓰도록 한 번 더 확인한다.
    여러 워커가 동시에 처음 켜질 때 PostgreSQL 이 '이미 있음' 오류를 낼 수
    있으므로, 문장마다 따로 실행하고 마지막에 실제로 있는지 확인한다.
    """
    kind = getattr(conn, "kind", "sqlite")
    if kind in _READY:
        return
    with _LOCK:
        if kind in _READY:
            return
        for table, create, index_col in _DDL:
            full = _tbl(conn, table)
            try:
                conn.execute(create.format(t=full))
                if index_col:
                    # 인덱스 이름도 w3d_ 를 붙인다 (10코어의 같은 이름 인덱스와 부딪히지 않게)
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_%s_%s ON %s(%s)"
                                 % (full, index_col, full, index_col))
                conn.commit()
            except Exception:              # 다른 워커가 먼저 만든 경우
                try:
                    conn.rollback()
                except Exception:
                    pass
        conn.all("SELECT name FROM " + _tbl(conn, "push_subscriptions") + " WHERE 1=0")
        _READY.add(kind)


# ------------------------------------------------------------- VAPID 키
PAIR_KEY = "vapid_keypair"            # 짝을 한 줄(JSON)로 — 한 번에 원자적으로 정해진다
DEFAULT_SUB = "mailto:wezest3d@example.com"   # VAPID 표준이 요구하는 연락처


def _b64(raw):
    """바이트 → base64url (패딩 없이)."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text):
    text = (text or "").strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _new_pair():
    """ECDSA P-256 키 한 쌍 — 공개키는 브라우저가 쓰는 65바이트 점 그대로."""
    key = ec.generate_private_key(ec.SECP256R1())
    priv = _b64(key.private_numbers().private_value.to_bytes(32, "big"))
    pub = _b64(key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    return priv, pub


def _public_of(priv_b64):
    """개인키에서 공개키를 다시 계산한다 (두 키가 짝이 맞는지 확인용)."""
    try:
        num = int.from_bytes(_unb64(priv_b64), "big")
        key = ec.derive_private_key(num, ec.SECP256R1())
        return _b64(key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    except Exception:
        return ""


def _pair_get(conn):
    """저장된 키 짝(JSON 한 줄)을 읽는다.  없거나 깨졌으면 None."""
    try:
        row = conn.one("SELECT value FROM " + _tbl(conn, "push_settings")
                       + " WHERE key=?", (PAIR_KEY,))
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return None
    if not row or not row["value"]:
        return None
    try:
        data = json.loads(row["value"])
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    priv, pub = str(data.get("private") or ""), str(data.get("public") or "")
    if not priv or not pub:
        return None
    if _public_of(priv) != pub:          # 짝이 어긋난 줄은 믿지 않는다
        return None
    return {"private": priv, "public": pub, "sub": str(data.get("sub") or DEFAULT_SUB)}


def vapid(conn):
    """VAPID 키를 돌려준다.  처음이면 만들어 DB 에 저장한다.

    짝(비밀키+공개키)을 push_settings 의 한 줄(JSON)로 넣고, 그 줄은 한 번
    정해지면 바꾸지 않는다.  두 워커가 동시에 처음 켜져도
    INSERT ... ON CONFLICT DO NOTHING 이 한쪽만 통과시키므로 모두 같은 짝을 쓴다.
    (낱개 행으로 따로 넣으면 서로 다른 워커의 공개키와 비밀키가 섞여,
     브라우저가 받은 공개키와 실제 서명 키가 달라져 알림이 거절될 수 있다.)

    환경변수(VAPID_PUBLIC_KEY · VAPID_PRIVATE_KEY · VAPID_CLAIMS_SUB)가 있으면
    그 값을 먼저 쓴다.
    """
    env_pub = (_DEPS.get("public_key") or "").strip()
    env_priv = (_DEPS.get("private_key") or "").strip()
    env_sub = (_DEPS.get("claims_sub") or "").strip()

    if env_priv and env_pub:
        return {"public": env_pub, "private": env_priv, "sub": env_sub or DEFAULT_SUB}

    saved = _pair_get(conn)
    if saved:
        return {"public": saved["public"], "private": saved["private"],
                "sub": env_sub or saved["sub"]}

    if not HAVE_CRYPTO:
        raise RuntimeError("cryptography 가 없어 VAPID 키를 만들 수 없어요")
    priv, pub = _new_pair()
    sub = env_sub or DEFAULT_SUB
    blob = json.dumps({"private": priv, "public": pub, "sub": sub})
    conn.execute(
        "INSERT INTO " + _tbl(conn, "push_settings") + "(key, value) VALUES(?,?)"
        " ON CONFLICT(key) DO NOTHING", (PAIR_KEY, blob))
    conn.commit()

    saved = _pair_get(conn)             # 다른 워커가 먼저 넣었으면 그 짝을 따른다
    if saved:
        return {"public": saved["public"], "private": saved["private"],
                "sub": env_sub or saved["sub"]}

    # 저장된 줄이 깨져 있던 경우에만 내가 만든 짝으로 고친다
    try:
        conn.execute("UPDATE " + _tbl(conn, "push_settings")
                     + " SET value=? WHERE key=?", (blob, PAIR_KEY))
        conn.commit()
    except Exception:
        conn.rollback()
    return {"public": pub, "private": priv, "sub": sub}


# --------------------------------------------------------------- 구독 보관
MAX_ENDPOINT = 800


def valid_subscription(endpoint, p256dh, auth):
    """브라우저가 보낸 구독 값의 모양을 확인한다."""
    if not isinstance(endpoint, str) or not endpoint.startswith("https://"):
        return "구독 주소(endpoint)를 읽지 못했어요"
    if len(endpoint) > MAX_ENDPOINT:
        return "구독 주소가 너무 길어요"
    if not isinstance(p256dh, str) or not (20 <= len(p256dh) <= 200):
        return "구독 열쇠(p256dh)를 읽지 못했어요"
    if not isinstance(auth, str) or not (5 <= len(auth) <= 100):
        return "구독 열쇠(auth)를 읽지 못했어요"
    return ""


def save_subscription(conn, name, endpoint, p256dh, auth, ua=""):
    """같은 주소의 구독은 새 값으로 바꾼다 (다른 사람이 다시 켜도 그 사람 것으로)."""
    ts = _iso()
    conn.execute(
        "INSERT INTO " + _tbl(conn, "push_subscriptions")
        + "(name, endpoint, p256dh, auth, ua, created_at, seen_at)"
        " VALUES(?,?,?,?,?,?,?)"
        " ON CONFLICT(endpoint) DO UPDATE SET name=excluded.name,"
        " p256dh=excluded.p256dh, auth=excluded.auth, ua=excluded.ua,"
        " seen_at=excluded.seen_at",
        (name, endpoint, p256dh, auth, (ua or "")[:200], ts, ts))
    conn.commit()
    return device_count(conn, name)


def drop_subscription(conn, name, endpoint):
    cur = conn.execute(
        "DELETE FROM " + _tbl(conn, "push_subscriptions")
        + " WHERE endpoint=? AND name=?", (endpoint, name))
    conn.commit()
    try:
        return cur.rowcount or 0
    except Exception:
        return 1


def device_count(conn, name):
    row = conn.one(
        "SELECT COUNT(*) AS c FROM " + _tbl(conn, "push_subscriptions")
        + " WHERE name=?", (name,))
    return int(row["c"] if row else 0)


# ------------------------------------------------------------------ 발송
TEXTS = {
    "enter": ("🟢 {name}님이 라운지에 들어왔어요!", "지금 3D 라운지에서 만나요"),
}
# 몇 초 동안 신호가 끊겼다가 다시 오면 '새로 들어온 것'으로 볼까.
#   · 하트비트는 0.2~0.5초마다 오므로 이 시간이면 충분히 벌어진 것이다.
#   · presence 를 DB 에 저장하는 간격(30초)보다 넉넉히 커야, 서버가 다시 떠서
#     기억을 잃은 뒤에도 아직 방에 있던 사람에게 "들어왔다"고 잘못 알리지 않는다.
ENTRY_ABSENT = 60
# 같은 사람 입장 알림은 이 시간(초)에 한 번만 — 새로고침·끊김 도배를 막는다.
#   (퇴장→재입장 간격 ENTRY_ABSENT 보다 짧게 두어, 진짜 재입장은 막지 않는다.)
NOTIFY_COOLDOWN = 120
NO_NAME = ("", "게스트", "guest", "Guest")   # 이름 없는 손님에게는 알리지 않는다
_SENT_AT = {}                 # name → 마지막으로 알린 시각 (같은 프로세스 안에서만)
_LAST_LEFT = {}               # name → 마지막 퇴장 신호 시각
_SEEN_LOCK = threading.Lock()


def _payload(kind, name):
    title, body = TEXTS.get(kind, ("WEZEST 라운지", "{name}님의 새 소식이 있어요"))
    return json.dumps({
        "title": title.format(name=name or "파트너"),
        "body": body,
        "url": "/",
        "kind": kind,
        # 같은 tag 로 다시 알릴 때도 소리·진동이 나도록(renotify) 한 종류로 묶는다.
        "tag": "w3d-" + (kind or "notice"),
    }, ensure_ascii=False)


def notify(kind, actor_name):
    """새 소식 알림을 '구독한 다른 기기'로 보낸다.  요청은 기다리지 않는다."""
    if not configured():
        return False
    if not actor_name or actor_name in NO_NAME:
        return False
    try:
        threading.Thread(
            target=_send_worker, args=(kind, actor_name), daemon=True
        ).start()
        return True
    except Exception:
        traceback.print_exc()
        return False


def notify_message(actor_name, title, body, tag="w3d-notice", url="/"):
    """제목·본문을 직접 정해 '구독한 다른 기기'로 보낸다 (새 약속 알림 등).

    notify() 는 미리 정한 문구(TEXTS)만 보낼 수 있어서, 약속처럼 내용이 매번
    달라지는 소식은 이쪽을 쓴다.  actor_name 이 한 행동이므로 그 사람 기기는 뺀다.
    요청은 기다리지 않는다.
    """
    if not configured() or not actor_name:
        return False
    try:
        threading.Thread(target=_send_custom,
                         args=(actor_name, title, body, tag, url),
                         daemon=True).start()
        return True
    except Exception:
        traceback.print_exc()
        return False


def _mark_once(name, seconds):
    """같은 사람에게 seconds 안에 한 번만 보내기로 표시한다."""
    now_ts = time.time()
    with _SEEN_LOCK:
        if now_ts - _SENT_AT.get(name, 0) < seconds:
            return False
        _SENT_AT[name] = now_ts
        return True


def mark_leave(name, now_epoch=None):
    """퇴장 신호 — 이 사람이 '지금 나갔다'는 시각을 기억해 둔다.

    나간 시각을 알면, 곧바로 다시 들어온 새로고침은 조용히 넘기고
    한참 뒤에 돌아온 진짜 재입장만 알릴 수 있다.
    """
    if not name or name in NO_NAME:
        return
    stamp = time.time() if now_epoch is None else float(now_epoch)
    with _SEEN_LOCK:
        _LAST_LEFT[name] = stamp


def notify_entry(name, prev_updated=0.0, now_epoch=None, absent_after=None):
    """라운지에 '새로 들어온' 순간인지 보고, 맞으면 알림을 예약한다.

    prev_updated 는 이번 신호 직전에 이 사람의 presence 가 남아 있던 시각(epoch)이다.
    프로세스 메모리에 있으면 그 값, 없으면 DB(w3d_presence.updated)에서 읽어 넘긴다.
    퇴장 신호를 받아 두었으면 그 시각을 함께 본다(둘 중 더 최근 것).

    계속 접속 중이던 사람(0.2~0.5초마다 오는 하트비트)은 간격이 짧아 여기서 걸러지므로
    알림이 쏟아지지 않는다.
    """
    if not configured() or not name or name in NO_NAME:
        return False
    now_epoch = time.time() if now_epoch is None else float(now_epoch)
    limit = ENTRY_ABSENT if absent_after is None else float(absent_after)
    with _SEEN_LOCK:
        last_left = _LAST_LEFT.get(name, 0.0)
    try:
        prev = max(float(prev_updated or 0), last_left)
    except (TypeError, ValueError):
        prev = last_left
    # 계속 있던 사람: 직전 신호와의 간격이 짧다 → 하트비트일 뿐, 알리지 않는다
    if prev and (now_epoch - prev) <= limit:
        return False
    if not _mark_once(name, NOTIFY_COOLDOWN):
        return False
    return notify("enter", name)


def _subs(conn, exclude_name=""):
    ensure_tables(conn)
    sql = ("SELECT name, endpoint, p256dh, auth FROM "
           + _tbl(conn, "push_subscriptions"))
    params = ()
    if exclude_name:
        sql += " WHERE name<>?"
        params = (exclude_name,)
    return conn.all(sql, params)


def _send_one(sub, vapid_keys, payload, timeout=10):
    """한 구독으로 알림 한 번.  'ok' · 'gone'(404·410) · 'fail' 을 돌려준다."""
    info = {
        "endpoint": sub["endpoint"],
        "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]},
    }
    try:
        webpush(
            subscription_info=info,
            data=payload,
            vapid_private_key=vapid_keys["private"],
            vapid_claims={"sub": vapid_keys["sub"]},
            timeout=timeout,
        )
        return "ok"
    except WebPushException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", 0) or 0
        if status in (404, 410):
            return "gone"
        if status == 403:
            # 브라우저가 예전 공개키로 구독해 둔 경우(서버 VAPID 키가 바뀐 뒤)다.
            # 구독은 살려 두고, 앱을 열면 그 기기가 새 키로 다시 구독한다.
            print("[push] 발송 거절 403 — 구독을 새 키로 다시 만들어야 해요", flush=True)
            return "fail"
        print("[push] 발송 실패 %s %s" % (status, exc), flush=True)
        return "fail"
    except Exception as exc:                        # 네트워크 등 — 구독은 살려 둔다
        print("[push] 발송 오류 %s" % exc, flush=True)
        return "fail"


def _send_worker(kind, actor_name):
    conn = None
    try:
        db = _DEPS.get("db")
        if db is None:
            return
        conn = db()
        keys = vapid(conn)
        subs = _subs(conn, exclude_name=actor_name)
    except Exception:
        traceback.print_exc()
        return
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    if not subs:
        return
    payload = _payload(kind, actor_name)
    dead = []
    for sub in subs:
        if _send_one(sub, keys, payload) == "gone":
            dead.append(sub["endpoint"])
    if dead:
        _drop_dead(dead)


def _send_custom(actor_name, title, body, tag, url):
    """notify_message() 의 실제 발송 — _send_worker 와 같은 방식, 문구만 직접."""
    conn = None
    try:
        db = _DEPS.get("db")
        if db is None:
            return
        conn = db()
        keys = vapid(conn)
        subs = _subs(conn, exclude_name=actor_name)
    except Exception:
        traceback.print_exc()
        return
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    if not subs:
        return
    payload = json.dumps({
        "title": title,
        "body": body,
        "url": url or "/",
        "kind": tag,
        "tag": tag,
    }, ensure_ascii=False)
    dead = []
    for sub in subs:
        if _send_one(sub, keys, payload) == "gone":
            dead.append(sub["endpoint"])
    if dead:
        _drop_dead(dead)


def _drop_dead(endpoints):
    """만료된 구독 정리 — 새 연결로 지운다 (방금 쓴 연결은 닫혔다)."""
    try:
        conn = _DEPS["db"]()
    except Exception:
        return
    try:
        for endpoint in endpoints:
            conn.execute("DELETE FROM " + _tbl(conn, "push_subscriptions")
                         + " WHERE endpoint=?", (endpoint,))
        conn.commit()
    except Exception:
        traceback.print_exc()
    finally:
        try:
            conn.close()
        except Exception:
            pass


def send_test(name):
    """내 기기로만 시험 발송.  (sent, failed) 를 돌려준다."""
    if not configured() or not name:
        return 0, 0
    conn = _DEPS["db"]()
    try:
        ensure_tables(conn)
        keys = vapid(conn)
        subs = conn.all(
            "SELECT name, endpoint, p256dh, auth FROM "
            + _tbl(conn, "push_subscriptions") + " WHERE name=?", (name,))
    finally:
        conn.close()
    payload = json.dumps({
        "title": "🔔 알림이 잘 오고 있어요!",
        "body": "WEZEST 라운지 알림이 이 기기에 도착했어요.",
        "url": "/",
        "kind": "test",
    }, ensure_ascii=False)
    sent = failed = 0
    dead = []
    for sub in subs:
        result = _send_one(sub, keys, payload, timeout=8)
        if result == "ok":
            sent += 1
        else:
            failed += 1
            if result == "gone":
                dead.append(sub["endpoint"])
    if dead:
        _drop_dead(dead)
    return sent, failed


# ------------------------------------------------------------------ 정기 알림
# 매일 KST 08:00 — 것모닝 카페 인증 / 22:00 — 10코어·코인.
#   · 서버가 깨어 있으면 app.py 가 띄운 스레드가 스스로 보낸다.
#   · Render 무료 플랜은 15분 놀면 잠들어 스레드도 멈추므로, 바같에서
#     /api/push/daily_tick 을 불러 주는 정기 실행을 함께 쓴다(정기 실행이 주 경로).
#   · 어느 쪽이 먼저 오든·두 번 불려도 w3d_push_daily_log 가 하루 한 번으로 막는다.
DAILY_SLOTS = {
    "morning_08": {
        "hour": 8,
        "title": "☕ 것모닝 인증 시간이에요!",
        "body": "것모닝 카페에 들러 오늘의 것모닝 인증을 남겨 보세요!",
        "url": "/?zone=cafe",
        "tag": "w3d-goodmorning",
    },
    "night_22": {
        "hour": 22,
        "title": "✅ 10코어 체크할 시간이에요!",
        "body": "오늘 10코어 완료하고 코인 꼭 챙겨 받으세요!",
        "url": "/?open=stamp",
        "tag": "w3d-10core",
    },
}

# 바같(정기 실행)에서 부를 때 쓰는 열쇠.  Render 환경변수 PUSH_TICK_KEY 가 있으면
# 그 값, 없으면 아래 기본값.  하루 두 번·시간대별 한 번만 나가므로 이 정도로 충분하다.
DEFAULT_TICK_KEY = "wezest-3d-alarm"


def tick_key():
    return (os.environ.get("PUSH_TICK_KEY") or "").strip() or DEFAULT_TICK_KEY


def tick_allowed(given):
    return hmac.compare_digest(str(given or ""), tick_key())


def slot_for_hour(hour):
    """지금 시각(KST)이 어느 시간대 알림에 해당하나 (정기 실행이 놓친 때의 보충용)."""
    try:
        hour = int(hour)
    except (TypeError, ValueError):
        return ""
    if 5 <= hour < 14:
        return "morning_08"
    if 19 <= hour < 24:
        return "night_22"
    return ""


def _daily_payload(slot):
    spec = DAILY_SLOTS[slot]
    return json.dumps({
        "title": spec["title"],
        "body": spec["body"],
        "url": spec["url"],
        "kind": slot,
        "tag": spec["tag"],
    }, ensure_ascii=False)


def daily_sent(conn, day, slot):
    row = conn.one("SELECT day FROM " + _tbl(conn, "push_daily_log")
                   + " WHERE day=? AND slot=?", (day, slot))
    return bool(row)


def _daily_update(day, slot, sent, failed):
    """발송 결과를 이력에 적는다 (새 연결 — 방금 쓴 연결은 닫혔다)."""
    try:
        conn = _DEPS["db"]()
    except Exception:
        return
    try:
        conn.execute("UPDATE " + _tbl(conn, "push_daily_log")
                     + " SET sent=?, failed=?, sent_at=? WHERE day=? AND slot=?",
                     (sent, failed, _iso(), day, slot))
        conn.commit()
    except Exception:
        traceback.print_exc()
    finally:
        try:
            conn.close()
        except Exception:
            pass


def send_daily(slot, dry=False, day=None):
    """오늘(KST) 그 시간대 알림을 구독한 '모든' 기기로 보낸다.

    w3d_push_daily_log 에 (날짜, 시간대)를 먼저 적어 잡고(claim) 보낸다.
    이미 적혀 있으면 아무것도 보내지 않는다 — 서버 스레드와 바같 호출이 겹쳐도,
    같은 날 두 번 불러도 딱 한 번만 나간다.

    dry=True 면 아무것도 보내지도, 적지도 않고 '몇 대에 갈지'만 센다
    (운영 DB 에 흔적을 남기지 않고 확인할 때 쓴다).
    """
    spec = DAILY_SLOTS.get(slot)
    if not spec:
        return {"ok": False, "error": "알 수 없는 시간대예요 (morning_08 · night_22)"}
    day = day or _now().strftime("%Y-%m-%d")
    conn = _DEPS["db"]()
    try:
        ensure_tables(conn)
        subs = conn.all("SELECT name, endpoint, p256dh, auth FROM "
                        + _tbl(conn, "push_subscriptions"))
        if dry:
            return {"ok": True, "day": day, "slot": slot, "dry": True,
                    "devices": len(subs), "sent": 0, "failed": 0,
                    "already": daily_sent(conn, day, slot),
                    "title": spec["title"], "body": spec["body"]}
        try:
            keys = vapid(conn)
        except Exception as exc:
            traceback.print_exc()
            return {"ok": False, "error": "알림 열쇠를 만들지 못했어요: %s" % exc}
        claimed = conn.try_execute(
            "INSERT INTO " + _tbl(conn, "push_daily_log")
            + "(day, slot, sent_at, sent, failed) VALUES(?,?,?,?,?)",
            (day, slot, _iso(), 0, 0))
        if claimed:
            conn.commit()          # 이 연결은 곧 닫힌다 — 적어 둔 것을 반드시 남긴다
        if not claimed:
            return {"ok": True, "day": day, "slot": slot, "devices": len(subs),
                    "sent": 0, "failed": 0, "already": True,
                    "title": spec["title"], "body": spec["body"]}
    finally:
        conn.close()

    payload = _daily_payload(slot)
    sent = failed = 0
    dead = []
    for sub in subs:
        result = _send_one(sub, keys, payload, timeout=10)
        if result == "ok":
            sent += 1
        else:
            failed += 1
            if result == "gone":
                dead.append(sub["endpoint"])
    if dead:
        _drop_dead(dead)
    _daily_update(day, slot, sent, failed)
    return {"ok": True, "day": day, "slot": slot, "devices": len(subs),
            "sent": sent, "failed": failed, "already": False,
            "title": spec["title"], "body": spec["body"]}


_DAILY_STARTED = [False]


def start_daily_thread(delay=45.0):
    """서버가 깨어 있는 동안 KST 08시·22시에 스스로 정기 알림을 보내는 스레드."""
    if _DAILY_STARTED[0] or os.environ.get("WEZEST3D_NO_DAILY") == "1":
        return False
    _DAILY_STARTED[0] = True

    def loop():
        time.sleep(delay)
        done = ""
        while True:
            try:
                now = _now()
                slot = slot_for_hour(now.hour)
                if not slot:
                    done = ""
                else:
                    day = now.strftime("%Y-%m-%d")
                    mark = day + " " + slot
                    if mark != done:
                        try:
                            result = send_daily(slot, day=day)
                            if result.get("ok"):
                                done = mark
                                print("[push] 정기 알림 %s → %s"
                                      % (slot, result), flush=True)
                        except Exception:
                            traceback.print_exc()
            except Exception:
                traceback.print_exc()
            time.sleep(20)

    threading.Thread(target=loop, daemon=True).start()
    return True


# ------------------------------------------------------------------ 라우트
def register(app):
    """app.py 가 부르는 한 줄 — /api/push/* 라우트를 붙인다."""
    from flask import Blueprint, jsonify, request

    bp = Blueprint("push", __name__)

    def _name(raw):
        fn = _DEPS.get("clean_name")
        return (fn(raw) if fn else None) or ""

    def _fail(message, code=400):
        return jsonify(ok=False, error=message), code

    @bp.get("/api/push/vapid_key")
    def api_push_vapid_key():
        """브라우저가 pushManager.subscribe 에 넣을 공개키."""
        if not configured():
            return jsonify(ok=False, error="알림 기능이 아직 준비되지 않았어요"), 503
        conn = _DEPS["db"]()
        try:
            ensure_tables(conn)
            keys = vapid(conn)
        except Exception:
            traceback.print_exc()
            return jsonify(ok=False, error="알림 열쇠를 만들지 못했어요"), 500
        finally:
            conn.close()
        return jsonify(ok=True, public_key=keys["public"])

    @bp.get("/api/push/status")
    def api_push_status():
        name = _name(request.args.get("name"))
        conn = _DEPS["db"]()
        try:
            ensure_tables(conn)
            count = device_count(conn, name) if name else 0
            day = _now().strftime("%Y-%m-%d")
            daily = [{"slot": slot, "at": "%02d:00" % spec["hour"],
                      "sent_today": daily_sent(conn, day, slot)}
                     for slot, spec in DAILY_SLOTS.items()]
        finally:
            conn.close()
        return jsonify(ok=True, enabled=configured(), devices=count, today=day,
                       daily=daily)

    @bp.route("/api/push/daily_tick", methods=["GET", "POST"])
    def api_push_daily_tick():
        """매일 08:00 · 22:00 정기 알림을 보내는 트리거 (바같 정기 실행이 부른다).

        GET  /api/push/daily_tick?slot=morning_08&key=...
        POST /api/push/daily_tick  {"slot":"night_22","key":"..."}
        열쇠는 헤더 X-Push-Key 로도 받는다(PUSH_TICK_KEY 환경변수, 없으면 기본값).
        slot 을 비우면 지금 KST 시각으로 고르고, dry=1 이면 보내지 않고 몇 대에
        갈지·오늘 이미 보냈는지만 돌려준다.
        """
        data = request.get_json(silent=True) or {}
        args = request.args
        given = (request.headers.get("X-Push-Key") or data.get("key")
                 or args.get("key") or "")
        if not tick_allowed(given):
            return jsonify(ok=False, error="열쇠가 맞지 않아요"), 401
        slot = str(data.get("slot") or args.get("slot") or "").strip()
        raw_dry = data.get("dry") if data.get("dry") is not None else args.get("dry")
        dry = str(raw_dry or "").strip().lower() in ("1", "true", "yes", "dry")
        if not slot:
            slot = slot_for_hour(_now().hour)
            if not slot:
                return jsonify(ok=True, slot="", sent=0, failed=0, already=False,
                               reason="지금은 정기 알림 시간대가 아니에요")
        if slot not in DAILY_SLOTS:
            return jsonify(ok=False,
                           error="slot 은 morning_08 또는 night_22 예요"), 400
        try:
            result = send_daily(slot, dry=dry)
        except Exception as exc:
            traceback.print_exc()
            return jsonify(ok=False, error="발송 중 오류: %s" % exc), 500
        return jsonify(result)

    @bp.post("/api/push/subscribe")
    def api_push_subscribe():
        data = request.get_json(silent=True) or {}
        keys = data.get("keys") if isinstance(data.get("keys"), dict) else {}
        endpoint = data.get("endpoint") or ""
        p256dh = keys.get("p256dh") or ""
        auth = keys.get("auth") or ""
        problem = valid_subscription(endpoint, p256dh, auth)
        if problem:
            return _fail(problem)
        name = _name(data.get("name"))
        conn = _DEPS["db"]()
        try:
            ensure_tables(conn)
            if not name:
                # 서비스 워커가 구독을 새로 발급받은 경우(이름을 모른다):
                # 예전 구독 주소나 같은 주소의 기록으로 주인을 찾아 잇는다.
                old_endpoint = data.get("old_endpoint") or ""
                row = None
                tbl = _tbl(conn, "push_subscriptions")
                if isinstance(old_endpoint, str) and old_endpoint:
                    row = conn.one(
                        "SELECT name FROM " + tbl + " WHERE endpoint=?",
                        (old_endpoint,))
                if not row:
                    row = conn.one(
                        "SELECT name FROM " + tbl + " WHERE endpoint=?",
                        (endpoint,))
                name = _name(row["name"]) if row else ""
                if row and name and old_endpoint and old_endpoint != endpoint:
                    conn.execute("DELETE FROM " + tbl + " WHERE endpoint=?",
                                 (old_endpoint,))
            if not name:
                return _fail("이름을 먼저 알려주세요")
            count = save_subscription(
                conn, name, endpoint, p256dh, auth, str(data.get("ua") or "")
            )
        finally:
            conn.close()
        return jsonify(ok=True, devices=count)

    @bp.post("/api/push/unsubscribe")
    def api_push_unsubscribe():
        data = request.get_json(silent=True) or {}
        endpoint = data.get("endpoint") or ""
        if not isinstance(endpoint, str) or not endpoint:
            return _fail("구독 주소를 읽지 못했어요")
        name = _name(data.get("name"))
        if not name:
            return _fail("이름을 먼저 알려주세요")
        conn = _DEPS["db"]()
        try:
            ensure_tables(conn)
            removed = drop_subscription(conn, name, endpoint)
            count = device_count(conn, name)
        finally:
            conn.close()
        return jsonify(ok=True, removed=removed, devices=count)

    @bp.post("/api/push/test")
    def api_push_test():
        """내 기기로만 시험 알림 (잘 오는지 확인용)."""
        if not configured():
            return jsonify(ok=False, error="알림 기능이 아직 준비되지 않았어요"), 503
        data = request.get_json(silent=True) or {}
        name = _name(data.get("name"))
        if not name:
            return _fail("이름을 먼저 알려주세요")
        sent, failed = send_test(name)
        if not sent and not failed:
            return jsonify(ok=False, error="이 계정에 켜 둔 알림이 없어요"), 400
        return jsonify(ok=True, sent=sent, failed=failed)

    app.register_blueprint(bp)
    return app
