"""이 앱만 쓰는 표(push_subscriptions · push_settings · device_tokens)를 둘 자리.

wezest-3d 는 wezest-10core 와 같은 Neon DB 를 함께 쓸 수 있다.  그 DB 의
public 스키마에는 10코어 앱의 표(profiles·push_subscriptions·settings …)가
이미 있는 경우가 많아서, 이름이 같은 표를 public 에 또 만들면
`CREATE TABLE IF NOT EXISTS` 가 기존 표를 그대로 두고 지나가 버리고,
그다음 조회에서 "column ... does not exist" 로 깨진다.

그래서 이 앱만 쓰는 표는 public 에 두지 않는다.
  · PostgreSQL : wezest3d 전용 스키마에 만들고, 이름에 wezest3d. 를 붙여 쓴다.
                  (스키마가 없으면 여기서 만든다)
  · 스키마를 만들 수 없는 권한이면 : 이름 앞에 w3d_ 를 붙여 public 에 만든다.
  · SQLite     : 그냥 표 이름 그대로.
어느 쪽이든 app.py 와 push_service.py 가 같은 이름을 쓰도록 name() 하나로 정한다.
"""

import threading

PG_SCHEMA = "wezest3d"
PREFIX = "w3d_"

_LOCK = threading.Lock()
_MODE = {}          # DB 종류 → "schema" | "prefix" | "plain"


def mode(conn):
    """이 연결에서 표를 어디에 둘지 정한다 (DB 종류마다 한 번)."""
    kind = getattr(conn, "kind", "sqlite")
    if kind != "postgres":
        return "plain"
    with _LOCK:
        if kind in _MODE:
            return _MODE[kind]
        try:
            conn.execute("CREATE SCHEMA IF NOT EXISTS " + PG_SCHEMA)
            conn.commit()
            _MODE[kind] = "schema"
        except Exception:                  # 스키마를 만들 권한이 없는 경우
            try:
                conn.rollback()
            except Exception:
                pass
            print("[wezest-3d] %s 스키마를 만들 수 없어 %s접두 이름을 씁니다"
                  % (PG_SCHEMA, PREFIX), flush=True)
            _MODE[kind] = "prefix"
        return _MODE[kind]


def name(conn, table):
    """SQL 에 넣을 표 이름 (스키마/접두 포함)."""
    how = mode(conn)
    if how == "schema":
        return PG_SCHEMA + "." + table
    if how == "prefix":
        return PREFIX + table
    return table


def reset():
    """테스트에서 DB 를 바꿔 끼울 때 결정을 다시 하게 한다."""
    with _LOCK:
        _MODE.clear()
