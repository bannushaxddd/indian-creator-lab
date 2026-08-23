from __future__ import annotations

import os
import re
import webbrowser
from pathlib import Path

from dotenv import load_dotenv

from .paths import ENV_PATH, ROOT

LINKS = {
    "youtube_enable_api": "https://console.cloud.google.com/flows/enableapi?apiid=youtube.googleapis.com",
    "youtube_new_project": "https://console.cloud.google.com/projectcreate",
    "youtube_credentials": "https://console.cloud.google.com/apis/credentials",
    "youtube_docs": "https://developers.google.com/youtube/v3/getting-started",
    "meta_apps": "https://developers.facebook.com/apps/creation/",
    "graph_explorer": "https://developers.facebook.com/tools/explorer/",
    "ig_get_started": "https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/get-started",
    "ig_business_discovery": "https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/business-discovery",
    "ig_switch_professional": "https://help.instagram.com/502981923235522",
}

YOUTUBE_KEY_RE = re.compile(r"^AIza[0-9A-Za-z\-_]{20,}$")


def upsert_env(updates: dict[str, str], path: Path | None = None) -> None:
    path = path or ENV_PATH
    if path.exists():
        text = path.read_text(encoding="utf-8")
    else:
        example = ROOT / ".env.example"
        text = example.read_text(encoding="utf-8") if example.exists() else ""
    for key, value in updates.items():
        pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
        line = f"{key}={value}"
        if pattern.search(text):
            text = pattern.sub(line, text)
        else:
            if text and not text.endswith("\n"):
                text += "\n"
            text += line + "\n"
    path.write_text(text, encoding="utf-8")
    load_dotenv(path, override=True)


def open_setup_pages() -> list[str]:
    urls = [
        LINKS["youtube_enable_api"],
        LINKS["youtube_credentials"],
        LINKS["meta_apps"],
        LINKS["graph_explorer"],
    ]
    for url in urls:
        webbrowser.open(url)
    return urls


def test_youtube_key(key: str) -> tuple[bool, str]:
    key = key.strip()
    if not key:
        return False, "YOUTUBE_API_KEY is empty"
    if not YOUTUBE_KEY_RE.match(key):
        return False, "That does not look like a Google API key (usually starts with AIza)"
    try:
        from googleapiclient.discovery import build
        from googleapiclient.errors import HttpError

        yt = build("youtube", "v3", developerKey=key, cache_discovery=False)
        resp = yt.channels().list(part="snippet", forHandle="@TechnicalGuruji").execute()
        items = resp.get("items") or []
        if not items:
            return True, "Key works, but @TechnicalGuruji returned no channel (still usable)"
        title = items[0]["snippet"]["title"]
        return True, f"Key works. Test channel: {title}"
    except HttpError as e:
        status = getattr(e.resp, "status", "?")
        if status in (400, 403):
            return False, (
                f"Google rejected the key (HTTP {status}). Enable YouTube Data API v3 "
                "on the same project that owns this key, wait 1–2 minutes, try again."
            )
        return False, f"YouTube API error HTTP {status}: {e}"
    except Exception as e:
        return False, str(e)


def print_instructions() -> None:
    print(
        """
============================================================
YOUTUBE + INSTAGRAM  —  official free keys
============================================================

YouTube (already working if doctor says OK)
  Enable API:  {youtube_enable_api}
  Create key:  {youtube_credentials}

Instagram (Meta Graph API — free, no credit card)
  1. Switch YOUR Instagram to Creator/Business:
     {ig_switch_professional}
  2. Link that IG account to a Facebook Page
  3. Create a Meta app (type: Business):
     {meta_apps}
  4. Add products: Instagram + Facebook Login for Business
  5. Graph API Explorer (this is the easiest token):
     {graph_explorer}
       User or Page token
       Permissions: instagram_basic, pages_show_list, pages_read_engagement
       Generate Access Token → copy it
  6. Save it:
       python -m src set-key instagram PASTE_TOKEN
     (IG user id is auto-detected from the token)

Docs: {ig_get_started}
Business Discovery (other public creators): {ig_business_discovery}

Then:
  python -m src doctor
  python -m src youtube
  python -m src instagram
  streamlit run app/dashboard.py
============================================================
""".format(
            **LINKS
        )
    )


def doctor() -> dict:
    load_dotenv(ENV_PATH, override=True)
    yt_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    ok_yt, msg_yt = test_youtube_key(yt_key)
    print(f"YouTube:    {'OK' if ok_yt else 'MISSING/FAIL'}  — {msg_yt}")
    try:
        from .instagram import test_instagram

        ok_ig, msg_ig = test_instagram()
    except Exception as e:
        ok_ig, msg_ig = False, str(e)
    print(f"Instagram:  {'OK' if ok_ig else 'MISSING/FAIL'}  — {msg_ig}")
    return {"youtube": ok_yt, "instagram": ok_ig}
