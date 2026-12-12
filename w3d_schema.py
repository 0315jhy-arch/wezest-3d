"""이 앱(WEZEST 3D 라운지)의 표 이름 — 모두 `w3d_` 접두를 붙인다.

wezest-3d 는 wezest-10core 와 **같은 Neon DB(public 스키마)** 를 함께 쓴다.
그래서 이 앱의 표는 이름 자체를 `w3d_` 로 시작하게 지어, 10코어의 표
(profiles·push_subscriptions·settings·board_events …)와 절대 부딪히지 않게 했다.

  · 10코어 `profiles`      ↔ 이 앱 `w3d_profiles`
  · 10코어 `board_events`  ↔ 이 앱 `w3d_board_events`
  · 10코어 `push_subscriptions` ↔ 이 앱 `w3d_push_subscriptions`

예전에는 `wezest3d` 전용 스키마에 표를 만들고 연결마다 `SET search_path` 로
가리키는 방식을 썼는데, Render 가 쓰는 PgBouncer(풀러) 환경에서는 그 설정이
연결 재사용 때 유지되지 않아 다시 public 을 보게 됐다.  표 이름을 바꾸면
DB 종류와 무관하게 같은 SQL 이 그대로 맞으므로 그런 함정이 없다.

SQL 안에는 `w3d_profiles` 처럼 접두까지 적어 쓴다(눈으로 확인하기 쉽고,
실수로 다른 앱의 표를 건드릴 일이 없다).  이 모듈은 표 이름을 만드는 곳이
한 군데로 모이도록 app.py·push_service.py 가 함께 쓰는 접두 정의다.
"""

PREFIX = "w3d_"

# 이 앱이 쓰는 표 (접두를 뗀 이름).  새 표를 더하면 여기에도 적는다.
TABLES = (
    "profiles", "checks", "coin_log", "presence", "board_events",
    "feed_posts", "feed_likes", "album", "wishes", "soop_attendance",
    "reviews", "goodmorning", "awards", "month_awards", "zone_sessions", "zone_joins",
    "zone_photos", "wish_prays", "item_memos", "cheer_msgs", "cheers",
    "push_subscriptions", "push_settings", "device_tokens",
)


def name(conn, table):
    """SQL 에 넣을 표 이름 — DB 종류(SQLite/PostgreSQL)와 상관없이 `w3d_` 접두."""
    return PREFIX + table


def reset():
    """예전 인터페이스 호환용.  이제 기억해 둘 상태가 없어 아무 일도 하지 않는다."""
    return None
