from __future__ import annotations

import os
import time

import requests
from dotenv import load_dotenv

from .db import get_db, utc_now

load_dotenv()

GRAPH = "https://graph.facebook.com/v22.0"
MEDIA_FIELDS = (
    "id,caption,like_count,comments_count,view_count,timestamp,"
    "media_type,media_product_type,permalink"
)


class InstagramError(RuntimeError):
    pass


def _token() -> str:
    token = os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip()
    if not token:
        raise SystemExit(
            "Missing INSTAGRAM_ACCESS_TOKEN. See SETUP.md (Graph API Explorer) "
            "then: python -m src set-key instagram YOUR_TOKEN"
        )
    return token


def graph_get(path: str, params: dict | None = None) -> dict:
    q = dict(params or {})
    q["access_token"] = _token()
    resp = requests.get(f"{GRAPH}/{path.lstrip('/')}", params=q, timeout=60)
    data = resp.json()
    if "error" in data:
        err = data["error"]
        raise InstagramError(
            f"{err.get('code')} {err.get('type')}: {err.get('message')}"
        )
    return data


def discover_ig_user() -> dict:
    """Find the Instagram professional account attached to this Facebook token."""
    data = graph_get(
        "me/accounts",
        {"fields": "name,instagram_business_account{id,username,name}"},
    )
    pages = data.get("data") or []
    for page in pages:
        ig = page.get("instagram_business_account") or {}
        if ig.get("id"):
            return {
                "page_name": page.get("name"),
                "ig_user_id": ig["id"],
                "ig_username": ig.get("username"),
                "ig_name": ig.get("name"),
            }
    me = graph_get("me", {"fields": "id,name"})
    raise InstagramError(
        "This Facebook token has no linked Instagram professional account. "
        "Convert the IG account to Creator/Business, link it to a Facebook Page, "
        f"then generate a new token. Logged in as {me.get('name')}."
    )


def test_instagram() -> tuple[bool, str]:
    token = os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip()
    if not token:
        return False, "INSTAGRAM_ACCESS_TOKEN is empty"
    try:
        info = discover_ig_user()
        uid = os.getenv("INSTAGRAM_USER_ID", "").strip()
        extra = ""
        if uid and uid != info["ig_user_id"]:
            extra = f" (env INSTAGRAM_USER_ID={uid} differs; collector will use {info['ig_user_id']})"
        return True, (
            f"Token works. IG @{info.get('ig_username')} "
            f"id={info['ig_user_id']} via Page {info.get('page_name')}{extra}"
        )
    except InstagramError as e:
        return False, str(e)
    except Exception as e:
        return False, str(e)


def _clean_handle(handle: str | None) -> str:
    return (handle or "").strip().lstrip("@").split("/")[-1]


def _ig_user_id() -> str:
    env_id = os.getenv("INSTAGRAM_USER_ID", "").strip()
    if env_id:
        return env_id
    return discover_ig_user()["ig_user_id"]


def fetch_profile(handle: str, media_limit: int = 50) -> dict:
    handle = _clean_handle(handle)
    fields = (
        f"business_discovery.username({handle})"
        "{id,username,name,biography,followers_count,media_count,website,"
        f"media.limit({media_limit}){{{MEDIA_FIELDS}}}}}"
    )
    data = graph_get(_ig_user_id(), {"fields": fields})
    disc = data.get("business_discovery")
    if not disc:
        raise InstagramError(
            f"@{handle} is not a public Instagram professional account "
            "(or Business Discovery is blocked in app Development mode)."
        )
    return disc


def collect_instagram(media_limit: int = 50, pause_sec: float = 0.4) -> dict:
    stats = {"ok": 0, "fail": 0, "posts": 0, "skipped_no_handle": 0}
    captured = utc_now()
    with get_db() as conn:
        creators = conn.execute(
            "SELECT id, name, niche, instagram FROM creators WHERE instagram IS NOT NULL AND instagram != ''"
        ).fetchall()
    if not creators:
        raise SystemExit("No Instagram handles in the creators table. Run python -m src init first.")

    _ = _ig_user_id()  # fail fast if token/page is wrong

    for c in creators:
        handle = _clean_handle(c["instagram"])
        if not handle:
            stats["skipped_no_handle"] += 1
            continue
        try:
            disc = fetch_profile(handle, media_limit=media_limit)
        except InstagramError as e:
            stats["fail"] += 1
            print(f"  FAIL @{handle:24} {c['name'][:28]:28} {e}")
            time.sleep(pause_sec)
            continue

        followers = int(disc.get("followers_count") or 0)
        media_count = int(disc.get("media_count") or 0)
        ig_id = disc.get("id")
        username = disc.get("username") or handle
        with get_db() as conn:
            conn.execute(
                """
                UPDATE creators SET
                    instagram = ?, ig_user_id = ?, ig_followers = ?,
                    ig_media_count = ?, updated_at = ?
                WHERE id = ?
                """,
                (username, ig_id, followers, media_count, captured, c["id"]),
            )
            media = ((disc.get("media") or {}).get("data")) or []
            for item in media:
                likes = int(item.get("like_count") or 0)
                comments = int(item.get("comments_count") or 0)
                views = item.get("view_count")
                views_i = int(views) if views is not None else None
                conn.execute(
                    """
                    INSERT INTO instagram_posts (
                        media_id, creator_id, username, caption, media_type,
                        media_product_type, permalink, published_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(media_id) DO UPDATE SET
                        caption=excluded.caption,
                        media_type=excluded.media_type,
                        media_product_type=excluded.media_product_type,
                        permalink=excluded.permalink,
                        updated_at=excluded.updated_at
                    """,
                    (
                        item["id"],
                        c["id"],
                        username,
                        (item.get("caption") or "")[:4000],
                        item.get("media_type"),
                        item.get("media_product_type"),
                        item.get("permalink"),
                        item.get("timestamp"),
                        captured,
                    ),
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO instagram_snapshots
                        (media_id, captured_at, like_count, comments_count, view_count)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (item["id"], captured, likes, comments, views_i),
                )
                stats["posts"] += 1
        stats["ok"] += 1
        print(
            f"  {c['niche']:8} @{username:24} {c['name'][:22]:22} "
            f"{len(media):3} posts  {followers:,} followers"
        )
        time.sleep(pause_sec)
    return stats
