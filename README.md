# Indian Creator Lab

**Live demo:** [know-stats.streamlit.app](https://know-stats.streamlit.app)

Score a draft YouTube video against a lab of **100 Indian creators** — 50 tech, 50 fashion / beauty / lifestyle — and see how it compares on views, engagement, length, and title patterns.

Built for creators and analysts who want an estimate *before* publishing, not a vanity dashboard after the fact.

---

## What it does

1. **Score my video** — title, length, niche, subscriber count, optional upload. Returns an estimated view range, engagement, a typical-vs-outlier label, and the closest videos already in the lab.
2. **Lab insights** — duration buckets, Shorts vs long-form, title-word lift, videos that beat *that creator’s own median* (so a 200k channel and Technical Guruji can be compared fairly).
3. **Collectors** — YouTube Data API v3 snapshots (views, likes, comments over time). Instagram Graph API is optional and not required for scoring.

The score is a comparison to this Indian watchlist, not a guarantee. Channel size still dominates. The useful output is the **range** and the **neighbours**, not a single magic number.

---

## Stack

| Layer | Choice |
|---|---|
| App | Streamlit |
| Data | SQLite (`data/analytics.db`) |
| Collect | YouTube Data API v3 |
| Features | pandas, duration / title / engagement rates |
| Model | scikit-learn `HistGradientBoostingRegressor` on watchlist videos |
| Video file | OpenCV (duration, aspect ratio) |

---

## What’s in the lab

About **3,500 YouTube videos** from Indian gadget, coding, and fashion/beauty channels. Metrics stored as snapshots so the same video can be re-measured later.

Public YouTube does not expose shares. Engagement here is `(likes + comments) / views`. Outlier score is `this video’s views / that creator’s median views`.

---

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env        # add YOUTUBE_API_KEY only if you want to refresh data
streamlit run app/dashboard.py
```

The committed database is enough to use **Score my video** and the charts. Refreshing the watchlist:

```bash
python -m src youtube
python -m src snapshot
python -m src analyze
```

---

## Project layout

```
app/dashboard.py      Streamlit UI (score + lab)
src/youtube.py        Data API collector
src/predict.py        Feature row, similar videos, view model
src/features.py       Engagement, outlier, title hooks
config/creators.yaml  50 tech + 50 fashion handles
data/analytics.db     Lab snapshot used in production
```

---

## Notes

- YouTube public view counting changed on 24 Aug 2026 (first-frame for long-form). Don’t mix pre- and post-change views in one story without a flag.
- Title-word lift is correlation. “budget” overperforming in this sample is not a posting rule.
- Instagram collection needs a Meta token; the live app does not depend on it.

---

Bannusha Shaik · [github.com/bannushaxddd](https://github.com/bannushaxddd)
