from __future__ import annotations

import os
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    for _k in ("YOUTUBE_API_KEY", "INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_USER_ID"):
        if _k in st.secrets:
            os.environ[_k] = str(st.secrets[_k])
except Exception:
    pass

from src.features import latest_instagram_frame, latest_video_frame, summary_tables  # noqa: E402
from src.predict import (  # noqa: E402
    advice,
    compare_to_lab,
    fit_models,
    inspect_video,
    predict,
    row_from_input,
    save_upload,
    similar_videos,
    viral_label,
)

st.set_page_config(page_title="Indian Creator Lab", layout="wide")
st.title("Indian Creator Lab")
st.caption("Upload your video → score it against Indian tech and fashion YouTube. Lab charts sit in the other tabs.")


@st.cache_data(ttl=60)
def load_videos() -> pd.DataFrame:
    return latest_video_frame()


@st.cache_data(ttl=60)
def load_instagram() -> pd.DataFrame:
    return latest_instagram_frame()


df = load_videos()
ig = load_instagram()

if df.empty and ig.empty:
    st.warning("No data yet. Run `python -m src youtube` and/or `python -m src instagram`.")
    st.stop()

tables = summary_tables(df) if not df.empty else {}
watch = tables.get("videos", df)
niches = ["all"] + sorted(
    {n for n in list(watch.get("niche", pd.Series(dtype=str)).dropna().unique()) + list(ig.get("niche", pd.Series(dtype=str)).dropna().unique()) if n}
)
niche = st.sidebar.selectbox("Niche", niches)

def _filter(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty or niche == "all" or "niche" not in frame.columns:
        return frame
    return frame[frame["niche"] == niche]

view = _filter(watch) if not watch.empty else watch
ig_view = _filter(ig)

st.sidebar.metric("YouTube videos", f"{len(view):,}")
st.sidebar.metric("Instagram posts", f"{len(ig_view):,}")
st.sidebar.caption("Refresh after a collect. Snapshots accumulate over days.")

k1, k2, k3, k4 = st.columns(4)
if not view.empty:
    k1.metric("YT median views", f"{int(view['view_count'].median()):,}")
    k2.metric("YT median engagement", f"{view['engagement_rate'].median():.2%}")
    k3.metric("Shorts share", f"{view['is_short'].mean():.0%}")
else:
    k1.metric("YT median views", "—")
    k2.metric("YT median engagement", "—")
    k3.metric("Shorts share", "—")
if not ig_view.empty:
    k4.metric("IG median likes", f"{int(ig_view['like_count'].median()):,}")
else:
    k4.metric("IG median likes", "—")

if ig.empty:
    tab_score, tab_overview, tab_creators, tab_content = st.tabs(
        ["Score my video", "Lab insights", "Creators", "Titles & timing"]
    )
    tab_ig = None
else:
    tab_score, tab_overview, tab_creators, tab_content, tab_ig = st.tabs(
        ["Score my video", "Lab insights", "Creators", "Titles & timing", "Instagram"]
    )

with tab_score:
    st.subheader("Will this travel?")
    st.write(
        "Upload a draft (or just type the title and length). The app compares it to the "
        f"{len(watch):,} Indian tech/fashion videos already in the lab and estimates views, "
        "engagement, and whether it looks typical or like an outlier. This is a comparison, not a promise."
    )
    if watch.empty:
        st.info("Need lab data first: `python -m src youtube`.")
    else:
        c1, c2 = st.columns(2)
        with c1:
            score_niche = st.selectbox("Your niche", ["tech", "fashion"], key="score_niche")
            score_title = st.text_input("Title you would publish", placeholder="I tried every phone under ₹20,000")
            score_subs = st.number_input("Your subscriber count", min_value=0, value=1000, step=100)
        with c2:
            uploaded = st.file_uploader("Your video (mp4 / mov / webm)", type=["mp4", "mov", "webm", "mkv"])
            duration_manual = st.number_input("Duration in seconds (if you are not uploading)", min_value=0, value=0, step=5)
            score_hour = st.slider("Publish hour (UTC)", 0, 23, 12)

        duration_sec = float(duration_manual)
        is_vertical = None
        if uploaded is not None:
            path = save_upload(uploaded)
            meta = inspect_video(path)
            if meta.get("duration_sec"):
                duration_sec = float(meta["duration_sec"])
                st.caption(
                    f"Read from file: {duration_sec:.0f}s"
                    + (f" · {meta['width']}×{meta['height']}" if meta.get("width") else "")
                    + (" · vertical (Short-like)" if meta.get("is_vertical") else "")
                )
            else:
                st.warning("Could not read duration from the file. Type the seconds on the left.")
            is_vertical = meta.get("is_vertical")

        go = st.button("Score this video", type="primary", disabled=not score_title or duration_sec <= 0)
        if go:
            models = fit_models(watch)
            row = row_from_input(
                title=score_title,
                niche=score_niche,
                duration_sec=duration_sec,
                subscriber_count=int(score_subs),
                is_vertical=is_vertical,
            )
            lab = compare_to_lab(watch, score_niche, duration_sec, 0, int(score_subs))
            if models:
                result = predict(models, row)
                lab = compare_to_lab(
                    watch, score_niche, duration_sec, result["predicted_views"], int(score_subs)
                )
                label, blurb = viral_label(lab.get("percentile", 0.5))
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Estimated views", f"{result['predicted_views']:,}")
                m2.metric("Likely range", f"{result['views_low']:,} – {result['views_high']:,}")
                m3.metric("Estimated engagement", f"{result['predicted_engagement']:.1%}")
                m4.metric("Virality vs this lab", label)
                st.caption(blurb)
                st.caption(
                    f"Compared with {lab.get('bucket')} videos in {score_niche}. "
                    f"That bucket’s median in the lab is {lab.get('bucket_median_views') or 0:,} views. "
                    f"Model trained on {result['trained_on']:,} watchlist videos. "
                    "Channel size and luck still dominate — treat the range as the useful number."
                )
            else:
                st.warning("Not enough lab rows to fit a model. Showing bucket comparison only.")

            st.subheader("What the lab would change")
            for tip in advice(score_niche, duration_sec, score_title, lab):
                st.write(f"- {tip}")

            sim = similar_videos(watch, score_niche, duration_sec, score_title)
            st.subheader("Closest videos already in the lab")
            if sim.empty:
                st.write("No neighbours in this niche.")
            else:
                show = sim.copy()
                show["engagement_rate"] = show["engagement_rate"].map(lambda x: f"{x:.2%}")
                show["outlier_score"] = show["outlier_score"].map(lambda x: f"{x:.1f}x")
                st.dataframe(show, use_container_width=True, hide_index=True)

with tab_overview:
    if view.empty:
        st.info("No YouTube data. Run `python -m src youtube`.")
    else:
        st.subheader("Tech vs fashion")
        if not tables["by_niche"].empty:
            st.dataframe(tables["by_niche"], use_container_width=True, hide_index=True)

        st.subheader("Duration bucket vs median views")
        dur = tables["by_duration"]
        if not dur.empty:
            st.altair_chart(
                alt.Chart(dur.dropna(subset=["duration_bucket"]))
                .mark_bar()
                .encode(
                    x=alt.X("duration_bucket:N", title="Duration"),
                    y=alt.Y("median_views:Q", title="Median views"),
                    color="niche:N",
                    column="niche:N",
                    tooltip=["niche", "duration_bucket", "median_views", "median_engagement", "n"],
                ),
                use_container_width=True,
            )

        st.subheader("Videos that beat their own creator's median")
        outliers = (
            view.dropna(subset=["creator"])
            .sort_values("outlier_score", ascending=False)
            .head(25)[
                [
                    "niche",
                    "creator",
                    "title",
                    "view_count",
                    "outlier_score",
                    "engagement_rate",
                    "duration_sec",
                    "is_short",
                    "published_at",
                ]
            ]
        )
        outliers["engagement_rate"] = outliers["engagement_rate"].map(lambda x: f"{x:.2%}")
        outliers["outlier_score"] = outliers["outlier_score"].map(lambda x: f"{x:.1f}x")
        st.dataframe(outliers, use_container_width=True, hide_index=True)

with tab_creators:
    if view.empty:
        st.info("No YouTube data.")
    else:
        st.subheader("Watchlist leaderboard")
        ctab = tables["creators"]
        if niche != "all":
            ctab = ctab[ctab["niche"] == niche]
        show = ctab.copy()
        show["median_engagement"] = show["median_engagement"].map(lambda x: f"{x:.2%}")
        st.dataframe(show.head(100), use_container_width=True, hide_index=True)
        scatter_src = ctab[ctab["subscriber_count"] > 0]
        if not scatter_src.empty:
            st.altair_chart(
                alt.Chart(scatter_src)
                .mark_circle(size=80)
                .encode(
                    x=alt.X("subscriber_count:Q", scale=alt.Scale(type="log"), title="Subscribers"),
                    y=alt.Y("median_views:Q", scale=alt.Scale(type="log"), title="Median views"),
                    color="niche:N",
                    tooltip=["creator", "handle", "subscriber_count", "median_views", "videos"],
                )
                .interactive(),
                use_container_width=True,
            )

with tab_content:
    if view.empty:
        st.info("No YouTube data.")
    else:
        st.subheader("Publish hour vs median engagement")
        hour = tables["by_hour"]
        if niche != "all":
            hour = hour[hour["niche"] == niche]
        if not hour.empty:
            st.altair_chart(
                alt.Chart(hour)
                .mark_line(point=True)
                .encode(
                    x=alt.X("publish_hour:O", title="Hour (UTC)"),
                    y=alt.Y("median_engagement:Q", title="Median (likes+comments)/views"),
                    color="niche:N",
                    tooltip=["niche", "publish_hour", "median_engagement", "n"],
                ),
                use_container_width=True,
            )

        st.subheader("Title hook words — lift in median views")
        hook_cols = [c for c in view.columns if c.startswith("hook_")]
        rows = []
        for col in hook_cols:
            yes = view.loc[view[col] == 1, "view_count"]
            no = view.loc[view[col] == 0, "view_count"]
            if len(yes) < 8 or len(no) < 8:
                continue
            lift = (yes.median() / max(no.median(), 1)) - 1
            rows.append(
                {
                    "word": col[5:].replace("_", " "),
                    "videos_with_word": int(len(yes)),
                    "median_views_with": int(yes.median()),
                    "median_views_without": int(no.median()),
                    "lift": lift,
                }
            )
        if rows:
            hook_df = pd.DataFrame(rows).sort_values("lift", ascending=False)
            st.altair_chart(
                alt.Chart(hook_df)
                .mark_bar()
                .encode(
                    x=alt.X("lift:Q", title="View lift", axis=alt.Axis(format="%")),
                    y=alt.Y("word:N", sort="-x"),
                    tooltip=["word", "videos_with_word", "median_views_with", "lift"],
                ),
                use_container_width=True,
            )
            st.dataframe(hook_df, use_container_width=True, hide_index=True)

        st.subheader("Shorts vs long-form")
        fmt = (
            view.groupby(["niche", "is_short"], dropna=False)
            .agg(
                n=("video_id", "count"),
                median_views=("view_count", "median"),
                median_engagement=("engagement_rate", "median"),
            )
            .reset_index()
        )
        fmt["format"] = fmt["is_short"].map({1: "short", 0: "long-form"})
        st.dataframe(fmt.drop(columns=["is_short"]), use_container_width=True, hide_index=True)

if tab_ig is not None:
    with tab_ig:
        st.subheader("Tech vs fashion on Instagram")
        by_n = (
            ig_view.groupby("niche", dropna=False)
            .agg(
                posts=("media_id", "count"),
                creators=("creator", "nunique"),
                median_likes=("like_count", "median"),
                median_comments=("comments_count", "median"),
                median_views=("view_count", "median"),
                median_engagement=("engagement_rate", "median"),
                reels_share=("is_reel", "mean"),
            )
            .reset_index()
        )
        st.dataframe(by_n, use_container_width=True, hide_index=True)

        st.subheader("Reels vs feed / carousel")
        by_type = (
            ig_view.groupby(["niche", "media_product_type"], dropna=False)
            .agg(
                n=("media_id", "count"),
                median_likes=("like_count", "median"),
                median_comments=("comments_count", "median"),
                median_engagement=("engagement_rate", "median"),
            )
            .reset_index()
        )
        st.dataframe(by_type, use_container_width=True, hide_index=True)

        st.subheader("Posts that beat their own creator's median likes")
        out = (
            ig_view.dropna(subset=["creator"])
            .sort_values("outlier_score", ascending=False)
            .head(25)[
                [
                    "niche",
                    "creator",
                    "caption",
                    "like_count",
                    "comments_count",
                    "view_count",
                    "outlier_score",
                    "media_product_type",
                    "permalink",
                ]
            ]
            .copy()
        )
        out["caption"] = out["caption"].str.slice(0, 80)
        out["outlier_score"] = out["outlier_score"].map(lambda x: f"{x:.1f}x")
        st.dataframe(out, use_container_width=True, hide_index=True)

        st.subheader("Likes vs follower count")
        creators_ig = (
            ig_view.dropna(subset=["creator"])
            .groupby(["niche", "creator", "ig_followers"], dropna=False)
            .agg(median_likes=("like_count", "median"), posts=("media_id", "count"))
            .reset_index()
        )
        scatter = creators_ig[creators_ig["ig_followers"] > 0]
        if not scatter.empty:
            st.altair_chart(
                alt.Chart(scatter)
                .mark_circle(size=80)
                .encode(
                    x=alt.X("ig_followers:Q", scale=alt.Scale(type="log"), title="IG followers"),
                    y=alt.Y("median_likes:Q", scale=alt.Scale(type="log"), title="Median likes"),
                    color="niche:N",
                    tooltip=["creator", "ig_followers", "median_likes", "posts"],
                )
                .interactive(),
                use_container_width=True,
            )
