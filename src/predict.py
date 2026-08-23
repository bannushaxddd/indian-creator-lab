from __future__ import annotations

import math
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error

from .features import CAPS_RE, EMOJI_RE, HOOK_WORDS, QUESTION_RE

HOOK_COLS = ["hook_" + re.sub(r"[^a-z]+", "_", w) for w in HOOK_WORDS]


def duration_bucket(sec: float) -> str:
    sec = float(sec or 0)
    if sec <= 60:
        return "0-1m"
    if sec <= 180:
        return "1-3m"
    if sec <= 480:
        return "3-8m"
    if sec <= 900:
        return "8-15m"
    if sec <= 1800:
        return "15-30m"
    return "30m+"


def title_features(title: str) -> dict:
    title = title or ""
    lower = title.lower()
    feats = {
        "title_len": len(title),
        "title_words": len(title.split()),
        "has_question": int(bool(QUESTION_RE.search(title))),
        "has_emoji": int(bool(EMOJI_RE.search(title))),
        "caps_ratio": len(CAPS_RE.findall(title)) / max(len(title), 1),
    }
    for word, col in zip(HOOK_WORDS, HOOK_COLS):
        feats[col] = int(word in lower)
    return feats


def inspect_video(path: str | Path) -> dict:
    """Read duration and aspect ratio from an uploaded file. Optional OpenCV."""
    info = {"duration_sec": None, "width": None, "height": None, "is_vertical": None}
    try:
        import cv2

        cap = cv2.VideoCapture(str(path))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
        n = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        w = float(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = float(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        cap.release()
        if fps > 0 and n > 0:
            info["duration_sec"] = n / fps
        info["width"] = int(w) or None
        info["height"] = int(h) or None
        if w and h:
            info["is_vertical"] = h > w
    except Exception:
        pass
    return info


def save_upload(uploaded) -> Path:
    suffix = Path(uploaded.name).suffix or ".mp4"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(uploaded.getbuffer())
    tmp.close()
    return Path(tmp.name)


def _feature_matrix(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str], pd.DataFrame]:
    work = df.dropna(subset=["niche", "duration_sec"]).copy()
    if "source" in work.columns:
        work = work[work["source"] == "watchlist"]
    work["log_subs"] = np.log1p(work["subscriber_count"].clip(lower=0))
    work["is_tech"] = (work["niche"] == "tech").astype(int)
    cols = [
        "duration_sec",
        "is_short",
        "title_len",
        "title_words",
        "has_question",
        "has_emoji",
        "caps_ratio",
        "log_subs",
        "is_tech",
    ] + [c for c in HOOK_COLS if c in work.columns]
    X = work[cols].fillna(0)
    return work, cols, X


@dataclass
class FittedModels:
    view_model: HistGradientBoostingRegressor
    eng_model: HistGradientBoostingRegressor
    cols: list[str]
    view_mae: float
    sample_n: int


def fit_models(df: pd.DataFrame) -> FittedModels | None:
    work, cols, X = _feature_matrix(df)
    y_views = np.log1p(work["view_count"].clip(lower=0))
    y_eng = work["engagement_rate"].clip(lower=0, upper=1)
    mask = np.isfinite(y_views) & (work["view_count"] > 0) & (work["subscriber_count"] > 0)
    X, y_views, y_eng = X.loc[mask], y_views.loc[mask], y_eng.loc[mask]
    if len(X) < 80:
        return None
    view_model = HistGradientBoostingRegressor(max_depth=4, max_iter=120, random_state=7)
    eng_model = HistGradientBoostingRegressor(max_depth=3, max_iter=80, random_state=7)
    view_model.fit(X, y_views)
    eng_model.fit(X, y_eng)
    pred = view_model.predict(X)
    mae = float(mean_absolute_error(np.expm1(y_views), np.expm1(pred)))
    return FittedModels(view_model, eng_model, cols, mae, len(X))


def row_from_input(
    *,
    title: str,
    niche: str,
    duration_sec: float,
    subscriber_count: int,
    is_vertical: bool | None = None,
) -> pd.DataFrame:
    is_short = int((duration_sec or 0) <= 180 or bool(is_vertical))
    feats = title_features(title)
    feats.update(
        {
            "duration_sec": float(duration_sec or 0),
            "is_short": is_short,
            "log_subs": math.log1p(max(subscriber_count, 0)),
            "is_tech": int(niche == "tech"),
            "subscriber_count": subscriber_count,
            "niche": niche,
            "title": title,
        }
    )
    return pd.DataFrame([feats])


def predict(models: FittedModels, row: pd.DataFrame) -> dict:
    X = row.reindex(columns=models.cols, fill_value=0)
    log_views = float(models.view_model.predict(X)[0])
    views = max(0.0, float(np.expm1(log_views)))
    eng = float(np.clip(models.eng_model.predict(X)[0], 0, 1))
    # Band: model error is large on social data; show a wide range
    return {
        "predicted_views": int(views),
        "views_low": int(views * 0.35),
        "views_high": int(views * 2.8),
        "predicted_engagement": eng,
        "predicted_likes": int(views * eng * 0.75),
        "model_mae_views": models.view_mae,
        "trained_on": models.sample_n,
    }


def similar_videos(df: pd.DataFrame, niche: str, duration_sec: float, title: str, n: int = 8) -> pd.DataFrame:
    pool = df[(df["niche"] == niche) & (df["source"] == "watchlist")].copy()
    if pool.empty:
        pool = df[df["niche"] == niche].copy()
    if pool.empty:
        return pool
    dur = float(duration_sec or 0)
    pool["dur_dist"] = (pool["duration_sec"] - dur).abs() / max(dur, 30)
    tokens = set(re.findall(r"[a-z0-9]+", (title or "").lower()))
    stop = {"the", "a", "to", "of", "and", "in", "for", "on", "my", "i"}
    tokens -= stop

    def overlap(t: str) -> float:
        other = set(re.findall(r"[a-z0-9]+", str(t).lower())) - stop
        if not tokens or not other:
            return 0.0
        return len(tokens & other) / len(tokens | other)

    pool["title_sim"] = pool["title"].map(overlap)
    pool["score"] = pool["dur_dist"] - 0.8 * pool["title_sim"]
    cols = [
        "creator",
        "title",
        "view_count",
        "engagement_rate",
        "duration_sec",
        "is_short",
        "outlier_score",
    ]
    return pool.sort_values("score").head(n)[cols]


def compare_to_lab(
    df: pd.DataFrame,
    niche: str,
    duration_sec: float,
    pred_views: int,
    subscriber_count: int = 0,
) -> dict:
    pool = df[df["niche"] == niche]
    if pool.empty:
        return {}
    bucket = duration_bucket(duration_sec)
    same = pool.copy()
    same["bucket"] = same["duration_sec"].map(duration_bucket)
    bucket_med = same.loc[same["bucket"] == bucket, "view_count"].median()
    niche_med = pool["view_count"].median()
    vps = pred_views / max(int(subscriber_count), 1)
    pct = float((pool["views_per_sub"] < vps).mean()) if pred_views else 0.5
    return {
        "bucket": bucket,
        "bucket_median_views": int(bucket_med) if pd.notna(bucket_med) else None,
        "niche_median_views": int(niche_med) if pd.notna(niche_med) else None,
        "percentile": pct,
        "shorts_share": float(pool["is_short"].mean()),
        "best_bucket": same.groupby("bucket")["view_count"].median().idxmax()
        if not same.empty
        else None,
    }


def advice(niche: str, duration_sec: float, title: str, lab: dict) -> list[str]:
    tips = []
    bucket = duration_bucket(duration_sec)
    best = lab.get("best_bucket")
    feats = title_features(title)
    if niche == "tech" and bucket != "8-15m":
        tips.append(
            "In this lab, Indian tech videos around 8–15 minutes have the highest median views. "
            f"Yours is in the {bucket} bucket."
        )
    if niche == "fashion" and bucket in {"0-1m", "1-3m"}:
        tips.append(
            "Fashion Shorts are common here, but 15–30 minute vlogs had a much higher median view count. "
            "A longer cut of the same idea may travel further."
        )
    if best and best != bucket:
        tips.append(f"The strongest duration bucket in {niche} right now is {best}.")
    if niche == "tech" and not feats.get("hook_i_tried") and not feats.get("hook_budget") and not feats.get("hook_unboxing"):
        tips.append(
            'Tech titles with “I tried”, “budget”, or “unboxing” overperformed this sample. '
            "A more specific hook usually beats a generic “review”."
        )
    if niche == "fashion" and feats.get("hook_haul"):
        tips.append("“Haul” titles overperformed in the fashion sample — keep that specificity.")
    if feats.get("has_question") == 0 and niche == "tech":
        tips.append("A clear question or number in the title often helps click-through on tech.")
    if not tips:
        tips.append("Closest lab videos are listed below — match their length and title style more than their exact topic.")
    return tips


def viral_label(percentile: float) -> tuple[str, str]:
    if percentile >= 0.90:
        return "High upside", "This lines up with the top 10% of similar lab videos — still not a guarantee."
    if percentile >= 0.70:
        return "Above typical", "Stronger than most videos in this niche and length, if the audience actually clicks."
    if percentile >= 0.40:
        return "Typical", "Looks like an average video for this niche. Fine, not a breakout on these features alone."
    return "Below typical", "Length/title are weaker than what overperformed in this lab. The tips below matter more than the number."
