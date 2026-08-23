# Indian Creator Lab

Upload a draft video and score it against **100 Indian YouTube creators** (50 tech, 50 fashion / beauty / lifestyle). The lab tabs show duration, titles, and outlier videos. Instagram is optional.

Main screen: **Score my video**.

## Free deploy (Streamlit Community Cloud)

Repo is set up for [share.streamlit.io](https://share.streamlit.io). Main file: `app/dashboard.py`.

1. Fork or open this GitHub repo.
2. Go to https://share.streamlit.io and sign in with GitHub.
3. **New app** → this repo → branch `main` → main file `app/dashboard.py`.
4. Optional secrets (only if you want live YouTube recollect):

```toml
YOUTUBE_API_KEY = "AIza..."
```

The committed `data/analytics.db` is enough for scoring and dashboards. Do not put `.env` in git.

## Keys

Full click-path: [SETUP.md](SETUP.md)

| Platform | Free official link |
|---|---|
| Enable YouTube Data API v3 | https://console.cloud.google.com/flows/enableapi?apiid=youtube.googleapis.com |
| YouTube API key | https://console.cloud.google.com/apis/credentials |
| Meta app (Instagram) | https://developers.facebook.com/apps/creation/ |
| Instagram token (easiest) | https://developers.facebook.com/tools/explorer/ |
| Instagram docs | https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/get-started |

YouTube is already collected if `python -m src doctor` shows YouTube OK.

Instagram needs a **Creator/Business** IG account linked to a Facebook Page, then a Graph API token with `instagram_basic`, `pages_show_list`, `pages_read_engagement`.

```powershell
python -m src set-key instagram PASTE_TOKEN
python -m src instagram
streamlit run app/dashboard.py
```

## Watchlist

**Tech (50)** — gadget reviewers + coding/AI teachers: Technical Guruji, Trakin Tech, Tech Burner, Beebom, Geeky Ranjit, CodeWithHarry, Apna College, takeUforward, Krish Naik, … (`config/creators.yaml`)

**Fashion / beauty / lifestyle (50)** — Sejal Kumar, Komal Pandey, Kritika Khurana, Juhi Godambe, Shreya Jain, Malvika Sitlani, Aashna Shroff, Masoom Minawala, BeerBiceps, …

Each row has a YouTube handle and an Instagram handle.

## What it measures

**YouTube:** views, likes, comments, duration, Short vs long-form, publish hour, title hooks, outlier score (this video ÷ that creator’s median views).

**Instagram:** public likes, comments, views (when present), Reels vs feed, likes-per-follower, outlier vs that creator’s median likes. No competitor saves/shares/reach — Meta does not give those for other accounts.

## Commands

```powershell
cd C:\Users\Admin\indian-creator-analytics
.\.venv\Scripts\Activate.ps1

python -m src doctor
python -m src youtube
python -m src instagram
python -m src analyze
streamlit run app/dashboard.py

# later days — YouTube velocity
python -m src snapshot
```

## How to read it

- Compare **rates and outlier scores**, not raw views across niches.
- Shorts/Reels and long-form are different products.
- YouTube public view counting changed on **24 Aug 2026** (first-frame for long-form).
- Title-word lift is correlation, not a posting recipe.
