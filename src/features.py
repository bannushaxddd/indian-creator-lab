from __future__ import annotations

import re
from datetime import datetime, timezone

import pandas as pd

from .db import get_db

QUESTION_RE = re.compile(r"[?？]")
CAPS_RE = re.compile(r"[A-Z]")
EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F6FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA70-\U0001FAFF"
    "\u2600-\u26FF"
    "\u2700-\u27BF"
    "]+"
)
HOOK_WORDS = (
    "best",
    "vs",
    "under",
    "honest",
    "review",
    "unboxing",
    "secret",
    "don't",
    "dont",
    "never",
    "finally",
    "india",
    "indian",
    "haul",
    "grwm",
    "outfit",
    "budget",
    "worth",
    "broke",
    "i tried",
)


def latest_video_frame() -> pd.DataFrame:
    with get_db() as conn:
        videos = pd.read_sql_query(
            """
            SELECT
                v.video_id, v.creator_id, v.title, v.tags, v.published_at,
                v.duration_sec, v.is_short, v.source, v.category_id,
                c.name AS creator, c.niche, c.sub_niche, c.language,
                c.subscriber_count, c.handle
            FROM videos v
            LEFT JOIN creators c ON c.id = v.creator_id
            """,
            conn,
        )
        snaps = pd.read_sql_query(
            """
            SELECT s.*
            FROM snapshots s
            JOIN (
                SELECT video_id, MAX(captured_at) AS captured_at
                FROM snapshots
                GROUP BY video_id
            ) t ON t.video_id = s.video_id AND t.captured_at = s.captured_at
            """,
            conn,
        )
    if videos.empty:
        return videos
    df = videos.merge(snaps, on="video_id", how="left")
    df["published_at"] = pd.to_datetime(df["published_at"], utc=True, errors="coerce")
    now = datetime.now(timezone.utc)
    df["age_hours"] = (now - df["published_at"]).dt.total_seconds() / 3600
    df["publish_hour"] = df["published_at"].dt.hour
    df["publish_weekday"] = df["published_at"].dt.day_name()
    df["title"] = df["title"].fillna("")
    df["title_len"] = df["title"].str.len()
    df["title_words"] = df["title"].str.split().str.len()
    df["has_question"] = df["title"].str.contains(QUESTION_RE).astype(int)
    df["has_emoji"] = df["title"].apply(lambda t: int(bool(EMOJI_RE.search(t))))
    df["caps_ratio"] = df["title"].apply(
        lambda t: (len(CAPS_RE.findall(t)) / max(len(t), 1))
    )
    lower = df["title"].str.lower()
    for word in HOOK_WORDS:
        col = "hook_" + re.sub(r"[^a-z]+", "_", word)
        df[col] = lower.str.contains(re.escape(word), regex=True).astype(int)
    df["tag_count"] = df["tags"].fillna("").apply(lambda t: len([x for x in t.split("|") if x]))
    df["view_count"] = df["view_count"].fillna(0)
    df["like_count"] = df["like_count"].fillna(0)
    df["comment_count"] = df["comment_count"].fillna(0)
    df["subscriber_count"] = df["subscriber_count"].fillna(0)
    df["like_rate"] = df["like_count"] / df["view_count"].clip(lower=1)
    df["comment_rate"] = df["comment_count"] / df["view_count"].clip(lower=1)
    df["engagement_rate"] = (df["like_count"] + df["comment_count"]) / df["view_count"].clip(lower=1)
    df["views_per_sub"] = df["view_count"] / df["subscriber_count"].clip(lower=1)
    # Outlier vs this creator's own median (only watchlist videos with a creator)
    med = (
        df[df["creator_id"].notna()]
        .groupby("creator_id")["view_count"]
        .transform("median")
    )
    df["creator_median_views"] = med
    df["outlier_score"] = df["view_count"] / med.clip(lower=1)
    return df


def latest_instagram_frame() -> pd.DataFrame:
    with get_db() as conn:
        posts = pd.read_sql_query(
            """
            SELECT
                p.media_id, p.creator_id, p.username, p.caption, p.media_type,
                p.media_product_type, p.permalink, p.published_at,
                c.name AS creator, c.niche, c.sub_niche, c.ig_followers, c.handle
            FROM instagram_posts p
            LEFT JOIN creators c ON c.id = p.creator_id
            """,
            conn,
        )
        try:
            snaps = pd.read_sql_query(
                """
                SELECT s.*
                FROM instagram_snapshots s
                JOIN (
                    SELECT media_id, MAX(captured_at) AS captured_at
                    FROM instagram_snapshots
                    GROUP BY media_id
                ) t ON t.media_id = s.media_id AND t.captured_at = s.captured_at
                """,
                conn,
            )
        except Exception:
            return posts
    if posts.empty:
        return posts
    df = posts.merge(snaps, on="media_id", how="left")
    df["published_at"] = pd.to_datetime(df["published_at"], utc=True, errors="coerce")
    df["caption"] = df["caption"].fillna("")
    df["like_count"] = df["like_count"].fillna(0)
    df["comments_count"] = df["comments_count"].fillna(0)
    df["view_count"] = df["view_count"].fillna(0)
    df["ig_followers"] = df["ig_followers"].fillna(0)
    reach = df["view_count"].where(df["view_count"] > 0, df["ig_followers"].clip(lower=1))
    df["engagement_rate"] = (df["like_count"] + df["comments_count"]) / reach.clip(lower=1)
    df["likes_per_follower"] = df["like_count"] / df["ig_followers"].clip(lower=1)
    med = (
        df[df["creator_id"].notna()]
        .groupby("creator_id")["like_count"]
        .transform("median")
    )
    df["creator_median_likes"] = med
    df["outlier_score"] = df["like_count"] / med.clip(lower=1)
    df["is_reel"] = (df["media_product_type"].fillna("").str.upper() == "REELS").astype(int)
    return df


def summary_tables(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    if df.empty:
        return {}
    watch = df[df["source"] == "watchlist"].copy()
    if watch.empty:
        watch = df
    by_niche = (
        watch.groupby("niche", dropna=False)
        .agg(
            videos=("video_id", "count"),
            creators=("creator", "nunique"),
            median_views=("view_count", "median"),
            median_engagement=("engagement_rate", "median"),
            median_duration=("duration_sec", "median"),
            shorts_share=("is_short", "mean"),
        )
        .reset_index()
    )
    by_hour = (
        watch.dropna(subset=["niche"])
        .groupby(["niche", "publish_hour"])
        .agg(median_engagement=("engagement_rate", "median"), n=("video_id", "count"))
        .reset_index()
    )
    by_duration = watch.copy()
    by_duration["duration_bucket"] = pd.cut(
        by_duration["duration_sec"].fillna(0),
        bins=[-1, 60, 180, 480, 900, 1800, 10_000],
        labels=["0-1m", "1-3m", "3-8m", "8-15m", "15-30m", "30m+"],
    )
    duration = (
        by_duration.dropna(subset=["niche"])
        .groupby(["niche", "duration_bucket"], observed=False)
        .agg(median_views=("view_count", "median"), median_engagement=("engagement_rate", "median"), n=("video_id", "count"))
        .reset_index()
    )
    creators = (
        watch.dropna(subset=["creator"])
        .groupby(["niche", "creator", "handle", "subscriber_count"], dropna=False)
        .agg(
            videos=("video_id", "count"),
            median_views=("view_count", "median"),
            median_engagement=("engagement_rate", "median"),
            median_outlier=("outlier_score", "median"),
        )
        .reset_index()
        .sort_values(["niche", "median_outlier"], ascending=[True, False])
    )
    return {
        "by_niche": by_niche,
        "by_hour": by_hour,
        "by_duration": duration,
        "creators": creators,
        "videos": watch,
    }
