from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .paths import DATA_DIR, DB_PATH

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS creators (
    id INTEGER PRIMARY KEY,
    niche TEXT NOT NULL,              -- tech | fashion
    sub_niche TEXT,
    name TEXT NOT NULL,
    handle TEXT,
    youtube_id TEXT UNIQUE,
    instagram TEXT,
    language TEXT,
    subscriber_count INTEGER,
    video_count INTEGER,
    channel_view_count INTEGER,
    country TEXT,
    ig_user_id TEXT,
    ig_followers INTEGER,
    ig_media_count INTEGER,
    resolved INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS instagram_posts (
    media_id TEXT PRIMARY KEY,
    creator_id INTEGER REFERENCES creators(id),
    username TEXT,
    caption TEXT,
    media_type TEXT,
    media_product_type TEXT,
    permalink TEXT,
    published_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS instagram_snapshots (
    id INTEGER PRIMARY KEY,
    media_id TEXT NOT NULL REFERENCES instagram_posts(media_id),
    captured_at TEXT NOT NULL,
    like_count INTEGER,
    comments_count INTEGER,
    view_count INTEGER,
    UNIQUE(media_id, captured_at)
);

CREATE TABLE IF NOT EXISTS videos (
    video_id TEXT PRIMARY KEY,
    creator_id INTEGER REFERENCES creators(id),
    title TEXT,
    description TEXT,
    tags TEXT,
    published_at TEXT,
    duration_sec INTEGER,
    category_id TEXT,
    is_short INTEGER,
    thumbnail_url TEXT,
    source TEXT DEFAULT 'watchlist',  -- watchlist | chart
    chart_region TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    video_id TEXT NOT NULL REFERENCES videos(video_id),
    captured_at TEXT NOT NULL,
    view_count INTEGER,
    like_count INTEGER,
    comment_count INTEGER,
    UNIQUE(video_id, captured_at)
);

CREATE TABLE IF NOT EXISTS reddit_posts (
    post_id TEXT PRIMARY KEY,
    subreddit TEXT NOT NULL,
    group_name TEXT,                  -- jobs_tech | fashion_beauty
    title TEXT,
    selftext TEXT,
    author TEXT,
    score INTEGER,
    upvote_ratio REAL,
    num_comments INTEGER,
    created_utc TEXT,
    flair TEXT,
    url TEXT,
    permalink TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS reddit_snapshots (
    id INTEGER PRIMARY KEY,
    post_id TEXT NOT NULL REFERENCES reddit_posts(post_id),
    captured_at TEXT NOT NULL,
    score INTEGER,
    num_comments INTEGER,
    upvote_ratio REAL,
    UNIQUE(post_id, captured_at)
);

CREATE TABLE IF NOT EXISTS collect_runs (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    ok INTEGER,
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_videos_creator ON videos(creator_id);
CREATE INDEX IF NOT EXISTS idx_videos_published ON videos(published_at);
CREATE INDEX IF NOT EXISTS idx_snapshots_video ON snapshots(video_id, captured_at);
CREATE INDEX IF NOT EXISTS idx_ig_posts_creator ON instagram_posts(creator_id);
CREATE INDEX IF NOT EXISTS idx_ig_snaps ON instagram_snapshots(media_id, captured_at);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(path: Path | None = None) -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db_path = path or DB_PATH
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _ensure_columns(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(creators)").fetchall()}
    for name, ddl in (
        ("ig_user_id", "TEXT"),
        ("ig_followers", "INTEGER"),
        ("ig_media_count", "INTEGER"),
    ):
        if name not in cols:
            conn.execute(f"ALTER TABLE creators ADD COLUMN {name} {ddl}")


def init_db(conn: sqlite3.Connection | None = None) -> sqlite3.Connection:
    own = conn is None
    conn = conn or connect()
    conn.executescript(SCHEMA)
    _ensure_columns(conn)
    conn.commit()
    if own:
        return conn
    return conn


@contextmanager
def get_db():
    conn = init_db()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
