from __future__ import annotations

import os
import re
from datetime import datetime, timezone

import isodate
from dotenv import load_dotenv
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .config_load import load_creators
from .db import get_db, utc_now

load_dotenv()

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F6FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA70-\U0001FAFF"
    "\u2600-\u26FF"
    "\u2700-\u27BF"
    "]+"
)


def youtube_client():
    key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not key:
        raise SystemExit(
            "Missing YOUTUBE_API_KEY. Copy .env.example to .env and paste a Data API v3 key."
        )
    return build("youtube", "v3", developerKey=key, cache_discovery=False)


def parse_duration(iso: str | None) -> int:
    if not iso:
        return 0
    try:
        return int(isodate.parse_duration(iso).total_seconds())
    except Exception:
        return 0


def chunked(items: list, n: int):
    for i in range(0, len(items), n):
        yield items[i : i + n]


def seed_creators() -> int:
    """Insert the YAML watchlist. Does not hit the API."""
    rows = [c for c in load_creators() if not c.get("is_backup")]
    inserted = 0
    with get_db() as conn:
        for c in rows:
            existing = conn.execute(
                "SELECT id FROM creators WHERE handle = ? AND niche = ?",
                (c.get("handle"), c["niche"]),
            ).fetchone()
            if existing:
                continue
            conn.execute(
                """
                INSERT INTO creators
                    (niche, sub_niche, name, handle, youtube_id, instagram, language, resolved, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    c["niche"],
                    c.get("sub_niche"),
                    c["name"],
                    c.get("handle"),
                    c.get("youtube_id"),
                    c.get("instagram"),
                    c.get("language"),
                    utc_now(),
                ),
            )
            inserted += 1
    return inserted


def _channel_payload(item: dict) -> dict:
    sn = item.get("snippet") or {}
    st = item.get("statistics") or {}
    return {
        "youtube_id": item["id"],
        "name": sn.get("title"),
        "country": sn.get("country"),
        "subscriber_count": int(st.get("subscriberCount") or 0),
        "video_count": int(st.get("videoCount") or 0),
        "channel_view_count": int(st.get("viewCount") or 0),
    }


def resolve_creators(yt=None) -> dict:
    """Fill youtube_id + subscriber counts for seeded creators."""
    yt = yt or youtube_client()
    backups = [c for c in load_creators() if c.get("is_backup")]
    stats = {"resolved": 0, "failed": 0, "backups_used": 0}

    with get_db() as conn:
        pending = conn.execute(
            "SELECT * FROM creators WHERE resolved = 0 ORDER BY id"
        ).fetchall()

        for row in pending:
            channel = None
            err = None
            if row["youtube_id"]:
                try:
                    resp = (
                        yt.channels()
                        .list(part="snippet,statistics,contentDetails", id=row["youtube_id"])
                        .execute()
                    )
                    if resp.get("items"):
                        channel = _channel_payload(resp["items"][0])
                except HttpError as e:
                    err = str(e)
            if channel is None and row["handle"]:
                handle = row["handle"].lstrip("@")
                try:
                    resp = (
                        yt.channels()
                        .list(part="snippet,statistics,contentDetails", forHandle=f"@{handle}")
                        .execute()
                    )
                    if resp.get("items"):
                        channel = _channel_payload(resp["items"][0])
                except HttpError as e:
                    err = str(e)
            if channel is None:
                conn.execute(
                    "UPDATE creators SET last_error = ?, updated_at = ? WHERE id = ?",
                    (err or "not found", utc_now(), row["id"]),
                )
                stats["failed"] += 1
                continue
            conn.execute(
                """
                UPDATE creators SET
                    youtube_id = ?, name = COALESCE(?, name), country = ?,
                    subscriber_count = ?, video_count = ?, channel_view_count = ?,
                    resolved = 1, last_error = NULL, updated_at = ?
                WHERE id = ?
                """,
                (
                    channel["youtube_id"],
                    channel["name"],
                    channel["country"],
                    channel["subscriber_count"],
                    channel["video_count"],
                    channel["channel_view_count"],
                    utc_now(),
                    row["id"],
                ),
            )
            stats["resolved"] += 1

        # Fill failed slots from backups of the same niche
        failed = conn.execute(
            "SELECT * FROM creators WHERE resolved = 0"
        ).fetchall()
        used_ids = {
            r["youtube_id"]
            for r in conn.execute("SELECT youtube_id FROM creators WHERE youtube_id IS NOT NULL")
        }
        used_handles = {r["handle"] for r in conn.execute("SELECT handle FROM creators")}
        backup_pool = list(backups)
        for row in failed:
            replacement = None
            while backup_pool:
                cand = backup_pool.pop(0)
                if cand["niche"] != row["niche"]:
                    continue
                if cand.get("handle") in used_handles:
                    continue
                handle = (cand.get("handle") or "").lstrip("@")
                try:
                    resp = (
                        yt.channels()
                        .list(part="snippet,statistics,contentDetails", forHandle=f"@{handle}")
                        .execute()
                    )
                except HttpError:
                    continue
                if not resp.get("items"):
                    continue
                payload = _channel_payload(resp["items"][0])
                if payload["youtube_id"] in used_ids:
                    continue
                replacement = (cand, payload)
                break
            if not replacement:
                continue
            cand, payload = replacement
            conn.execute(
                """
                UPDATE creators SET
                    name = ?, handle = ?, youtube_id = ?, instagram = ?,
                    sub_niche = ?, language = ?, country = ?,
                    subscriber_count = ?, video_count = ?, channel_view_count = ?,
                    resolved = 1, last_error = NULL, updated_at = ?
                WHERE id = ?
                """,
                (
                    cand["name"],
                    cand.get("handle"),
                    payload["youtube_id"],
                    cand.get("instagram"),
                    cand.get("sub_niche"),
                    cand.get("language"),
                    payload["country"],
                    payload["subscriber_count"],
                    payload["video_count"],
                    payload["channel_view_count"],
                    utc_now(),
                    row["id"],
                ),
            )
            used_ids.add(payload["youtube_id"])
            used_handles.add(cand.get("handle"))
            stats["backups_used"] += 1
            stats["failed"] -= 1
            stats["resolved"] += 1
    return stats


def _uploads_playlist_id(yt, channel_id: str) -> str | None:
    resp = yt.channels().list(part="contentDetails", id=channel_id).execute()
    items = resp.get("items") or []
    if not items:
        return None
    return items[0]["contentDetails"]["relatedPlaylists"]["uploads"]


def _latest_video_ids(yt, playlist_id: str, limit: int) -> list[str]:
    ids: list[str] = []
    page = None
    while len(ids) < limit:
        req = yt.playlistItems().list(
            part="contentDetails",
            playlistId=playlist_id,
            maxResults=min(50, limit - len(ids)),
            pageToken=page,
        )
        resp = req.execute()
        for item in resp.get("items") or []:
            vid = (item.get("contentDetails") or {}).get("videoId")
            if vid:
                ids.append(vid)
        page = resp.get("nextPageToken")
        if not page:
            break
    return ids


def upsert_videos_and_snapshot(yt, video_ids: list[str], creator_id: int | None, source: str, region: str | None = None) -> int:
    if not video_ids:
        return 0
    captured = utc_now()
    written = 0
    with get_db() as conn:
        for batch in chunked(video_ids, 50):
            resp = (
                yt.videos()
                .list(part="snippet,statistics,contentDetails", id=",".join(batch))
                .execute()
            )
            for item in resp.get("items") or []:
                sn = item.get("snippet") or {}
                st = item.get("statistics") or {}
                duration = parse_duration((item.get("contentDetails") or {}).get("duration"))
                thumbs = sn.get("thumbnails") or {}
                thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url")
                tags = "|".join(sn.get("tags") or [])
                conn.execute(
                    """
                    INSERT INTO videos (
                        video_id, creator_id, title, description, tags, published_at,
                        duration_sec, category_id, is_short, thumbnail_url, source, chart_region, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(video_id) DO UPDATE SET
                        title=excluded.title,
                        description=excluded.description,
                        tags=excluded.tags,
                        duration_sec=excluded.duration_sec,
                        is_short=excluded.is_short,
                        thumbnail_url=excluded.thumbnail_url,
                        updated_at=excluded.updated_at
                    """,
                    (
                        item["id"],
                        creator_id,
                        sn.get("title"),
                        sn.get("description"),
                        tags,
                        sn.get("publishedAt"),
                        duration,
                        sn.get("categoryId"),
                        1 if 0 < duration <= 180 else 0,
                        thumb,
                        source,
                        region,
                        captured,
                    ),
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO snapshots
                        (video_id, captured_at, view_count, like_count, comment_count)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        item["id"],
                        captured,
                        int(st.get("viewCount") or 0),
                        int(st.get("likeCount") or 0),
                        int(st.get("commentCount") or 0),
                    ),
                )
                written += 1
    return written


def collect_watchlist(videos_per_creator: int | None = None) -> dict:
    yt = youtube_client()
    n = int(videos_per_creator or os.getenv("YOUTUBE_VIDEOS_PER_CREATOR") or 50)
    stats = {"creators": 0, "videos": 0, "errors": 0}
    with get_db() as conn:
        creators = conn.execute(
            "SELECT * FROM creators WHERE resolved = 1 AND youtube_id IS NOT NULL"
        ).fetchall()
    for c in creators:
        try:
            playlist = _uploads_playlist_id(yt, c["youtube_id"])
            if not playlist:
                stats["errors"] += 1
                continue
            ids = _latest_video_ids(yt, playlist, n)
            stats["videos"] += upsert_videos_and_snapshot(yt, ids, c["id"], "watchlist")
            stats["creators"] += 1
            print(f"  {c['niche']:8} {c['name'][:32]:32} {len(ids):3} videos")
        except HttpError as e:
            stats["errors"] += 1
            print(f"  FAIL {c['name']}: {e}")
    return stats


def collect_india_charts() -> dict:
    yt = youtube_client()
    # 28 = Science & Technology, 26 = Howto & Style (fashion/beauty), 24 = Entertainment
    categories = {"28": "tech", "26": "fashion", "24": "entertainment"}
    stats = {"videos": 0}
    for cat_id in categories:
        try:
            resp = (
                yt.videos()
                .list(
                    part="snippet,statistics,contentDetails",
                    chart="mostPopular",
                    regionCode="IN",
                    videoCategoryId=cat_id,
                    maxResults=50,
                )
                .execute()
            )
            ids = [item["id"] for item in resp.get("items") or []]
            # Attach to known creators when the channel is on the watchlist
            with get_db() as conn:
                known = {
                    r["youtube_id"]: r["id"]
                    for r in conn.execute(
                        "SELECT youtube_id, id FROM creators WHERE youtube_id IS NOT NULL"
                    )
                }
            # videos.list already returned items; still go through upsert for snapshots
            # but we need creator_id mapping — fetch channelId from snippet by reusing items
            captured = utc_now()
            with get_db() as conn:
                for item in resp.get("items") or []:
                    sn = item.get("snippet") or {}
                    st = item.get("statistics") or {}
                    duration = parse_duration((item.get("contentDetails") or {}).get("duration"))
                    thumbs = sn.get("thumbnails") or {}
                    thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url")
                    channel_id = sn.get("channelId")
                    creator_id = known.get(channel_id)
                    conn.execute(
                        """
                        INSERT INTO videos (
                            video_id, creator_id, title, description, tags, published_at,
                            duration_sec, category_id, is_short, thumbnail_url, source, chart_region, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(video_id) DO UPDATE SET
                            title=excluded.title,
                            source=CASE WHEN videos.source='watchlist' THEN videos.source ELSE excluded.source END,
                            chart_region=excluded.chart_region,
                            updated_at=excluded.updated_at
                        """,
                        (
                            item["id"],
                            creator_id,
                            sn.get("title"),
                            sn.get("description"),
                            "|".join(sn.get("tags") or []),
                            sn.get("publishedAt"),
                            duration,
                            sn.get("categoryId"),
                            1 if 0 < duration <= 180 else 0,
                            thumb,
                            "chart",
                            "IN",
                            captured,
                        ),
                    )
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO snapshots
                            (video_id, captured_at, view_count, like_count, comment_count)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            item["id"],
                            captured,
                            int(st.get("viewCount") or 0),
                            int(st.get("likeCount") or 0),
                            int(st.get("commentCount") or 0),
                        ),
                    )
                    stats["videos"] += 1
            print(f"  India mostPopular category {cat_id} ({categories[cat_id]}): {len(ids)} videos")
        except HttpError as e:
            print(f"  chart {cat_id} failed: {e}")
    return stats


def refresh_snapshots() -> int:
    """Re-pull stats for videos published in the last 14 days (velocity)."""
    yt = youtube_client()
    cutoff = datetime.now(timezone.utc).timestamp() - 14 * 86400
    cutoff_iso = datetime.fromtimestamp(cutoff, tz=timezone.utc).isoformat()
    with get_db() as conn:
        rows = conn.execute(
            "SELECT video_id FROM videos WHERE published_at >= ? ORDER BY published_at DESC",
            (cutoff_iso,),
        ).fetchall()
    ids = [r["video_id"] for r in rows]
    written = 0
    captured = utc_now()
    with get_db() as conn:
        for batch in chunked(ids, 50):
            resp = yt.videos().list(part="statistics", id=",".join(batch)).execute()
            for item in resp.get("items") or []:
                st = item.get("statistics") or {}
                conn.execute(
                    """
                    INSERT OR IGNORE INTO snapshots
                        (video_id, captured_at, view_count, like_count, comment_count)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        item["id"],
                        captured,
                        int(st.get("viewCount") or 0),
                        int(st.get("likeCount") or 0),
                        int(st.get("commentCount") or 0),
                    ),
                )
                written += 1
    return written
