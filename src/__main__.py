from __future__ import annotations

import argparse
import json

from .db import get_db, utc_now
from .features import latest_instagram_frame, latest_video_frame, summary_tables
from .instagram import collect_instagram, discover_ig_user
from .setup import doctor, open_setup_pages, print_instructions, upsert_env
from .youtube import (
    collect_india_charts,
    collect_watchlist,
    refresh_snapshots,
    resolve_creators,
    seed_creators,
)


def cmd_init(_args):
    n = seed_creators()
    print(f"Seeded {n} new creators into the database.")
    with get_db() as conn:
        counts = conn.execute(
            "SELECT niche, COUNT(*) AS n FROM creators GROUP BY niche"
        ).fetchall()
    for row in counts:
        print(f"  {row['niche']}: {row['n']}")


def cmd_resolve(_args):
    seed_creators()
    stats = resolve_creators()
    print(json.dumps(stats, indent=2))
    with get_db() as conn:
        failed = conn.execute(
            "SELECT niche, name, handle, last_error FROM creators WHERE resolved = 0"
        ).fetchall()
    if failed:
        print("Still unresolved:")
        for row in failed:
            print(f"  [{row['niche']}] {row['name']} @{row['handle']} — {row['last_error']}")


def cmd_youtube(args):
    seed_creators()
    print("Resolving channel IDs...")
    print(json.dumps(resolve_creators(), indent=2))
    print("Collecting latest uploads...")
    watch = collect_watchlist(videos_per_creator=args.per_creator)
    print("Watchlist:", json.dumps(watch))
    if not args.skip_charts:
        print("Collecting India mostPopular charts...")
        print("Charts:", json.dumps(collect_india_charts()))
    with get_db() as conn:
        conn.execute(
            "INSERT INTO collect_runs (source, started_at, finished_at, ok, notes) VALUES (?,?,?,?,?)",
            ("youtube", utc_now(), utc_now(), 1, json.dumps(watch)),
        )


def cmd_instagram(args):
    stats = collect_instagram(media_limit=args.limit)
    print(json.dumps(stats, indent=2))
    with get_db() as conn:
        conn.execute(
            "INSERT INTO collect_runs (source, started_at, finished_at, ok, notes) VALUES (?,?,?,?,?)",
            ("instagram", utc_now(), utc_now(), 1, json.dumps(stats)),
        )


def cmd_snapshot(_args):
    n = refresh_snapshots()
    print(f"Wrote YouTube snapshots for {n} recent videos.")


def cmd_status(_args):
    with get_db() as conn:
        creators = conn.execute(
            "SELECT niche, SUM(resolved) AS ok, COUNT(*) AS n FROM creators GROUP BY niche"
        ).fetchall()
        videos = conn.execute("SELECT COUNT(*) AS n FROM videos").fetchone()["n"]
        snaps = conn.execute("SELECT COUNT(*) AS n FROM snapshots").fetchone()["n"]
        ig = conn.execute("SELECT COUNT(*) AS n FROM instagram_posts").fetchone()["n"]
        last = conn.execute(
            "SELECT source, finished_at, notes FROM collect_runs ORDER BY id DESC LIMIT 5"
        ).fetchall()
    print("Creators:")
    for row in creators:
        print(f"  {row['niche']}: {row['ok']}/{row['n']} resolved")
    print(f"YouTube videos: {videos}")
    print(f"YouTube snapshots: {snaps}")
    print(f"Instagram posts: {ig}")
    if last:
        print("Recent runs:")
        for row in last:
            print(f"  {row['finished_at']} {row['source']}")


def cmd_setup(_args):
    print_instructions()
    urls = open_setup_pages()
    print("Opened in your browser:")
    for u in urls:
        print(f"  {u}")


def cmd_doctor(_args):
    doctor()


def cmd_set_key(args):
    if args.kind == "youtube":
        key = (args.values[0] if args.values else "").strip().strip('"').strip("'")
        if not key:
            raise SystemExit("Usage: python -m src set-key youtube AIzaSy....")
        upsert_env({"YOUTUBE_API_KEY": key})
        print("Saved YOUTUBE_API_KEY to .env")
        doctor()
        return
    if args.kind == "instagram":
        token = (args.values[0] if args.values else "").strip().strip('"').strip("'")
        if not token:
            raise SystemExit("Usage: python -m src set-key instagram ACCESS_TOKEN [IG_USER_ID]")
        updates = {"INSTAGRAM_ACCESS_TOKEN": token}
        if len(args.values) >= 2:
            updates["INSTAGRAM_USER_ID"] = args.values[1].strip()
        else:
            upsert_env(updates)
            try:
                info = discover_ig_user()
                updates["INSTAGRAM_USER_ID"] = info["ig_user_id"]
                print(f"Detected IG @{info.get('ig_username')} id={info['ig_user_id']}")
            except Exception as e:
                print(f"Saved token. Could not auto-detect IG user id yet: {e}")
                doctor()
                return
        upsert_env(updates)
        print("Saved Instagram token to .env")
        doctor()
        return
    raise SystemExit("kind must be youtube or instagram")


def cmd_analyze(_args):
    df = latest_video_frame()
    if df.empty:
        print("No YouTube videos yet. Run: python -m src youtube")
    else:
        tables = summary_tables(df)
        print("\n=== YouTube niche snapshot ===")
        print(tables["by_niche"].to_string(index=False))
        print("\n=== Duration vs views ===")
        print(tables["by_duration"].to_string(index=False))
        print("\n=== Top YouTube outliers ===")
        cols = [
            "niche",
            "creator",
            "title",
            "view_count",
            "outlier_score",
            "engagement_rate",
            "duration_sec",
            "is_short",
        ]
        top = (
            df.dropna(subset=["creator"])
            .sort_values("outlier_score", ascending=False)
            .head(15)[cols]
        )
        print(top.to_string(index=False))

        hook_cols = [c for c in df.columns if c.startswith("hook_")]
        if hook_cols:
            print("\n=== Title hook lift (median views with vs without word) ===")
            watch = df[df["source"] == "watchlist"]
            for niche, g in watch.groupby("niche"):
                print(f"\n{niche}:")
                for col in hook_cols:
                    yes = g.loc[g[col] == 1, "view_count"]
                    no = g.loc[g[col] == 0, "view_count"]
                    if len(yes) < 8 or len(no) < 8:
                        continue
                    lift = (yes.median() / max(no.median(), 1)) - 1
                    print(
                        f"  {col[5:]:12} n={len(yes):4}  lift={lift:+.0%}  "
                        f"median_views={int(yes.median()):,}"
                    )

    ig = latest_instagram_frame()
    if ig.empty:
        print("\nNo Instagram posts yet. Run: python -m src instagram")
        return
    print("\n=== Instagram niche snapshot ===")
    print(
        ig.groupby("niche", dropna=False)
        .agg(
            posts=("media_id", "count"),
            creators=("creator", "nunique"),
            median_likes=("like_count", "median"),
            median_comments=("comments_count", "median"),
            median_engagement=("engagement_rate", "median"),
            reels_share=("is_reel", "mean"),
        )
        .reset_index()
        .to_string(index=False)
    )
    print("\n=== Top Instagram outliers (likes vs that creator's median) ===")
    print(
        ig.dropna(subset=["creator"])
        .sort_values("outlier_score", ascending=False)
        .head(15)[
            ["niche", "creator", "caption", "like_count", "comments_count", "outlier_score", "media_product_type"]
        ]
        .assign(caption=lambda d: d["caption"].str.slice(0, 60))
        .to_string(index=False)
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m src",
        description="Indian tech + fashion analytics (YouTube + Instagram)",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("setup", help="Open free API-key pages").set_defaults(func=cmd_setup)
    sub.add_parser("doctor", help="Test whether .env keys actually work").set_defaults(func=cmd_doctor)
    sk = sub.add_parser("set-key", help="Save a key into .env then test it")
    sk.add_argument("kind", choices=["youtube", "instagram"])
    sk.add_argument("values", nargs="*")
    sk.set_defaults(func=cmd_set_key)

    sub.add_parser("init", help="Seed 100 creators into SQLite").set_defaults(func=cmd_init)
    sub.add_parser("resolve", help="Resolve YouTube channel IDs").set_defaults(func=cmd_resolve)

    y = sub.add_parser("youtube", help="Pull latest YouTube videos + India charts")
    y.add_argument("--per-creator", type=int, default=None)
    y.add_argument("--skip-charts", action="store_true")
    y.set_defaults(func=cmd_youtube)

    ig = sub.add_parser("instagram", help="Pull public IG posts via Business Discovery")
    ig.add_argument("--limit", type=int, default=50, help="Posts per creator")
    ig.set_defaults(func=cmd_instagram)

    sub.add_parser("snapshot", help="Re-pull YouTube stats for videos from the last 14 days").set_defaults(
        func=cmd_snapshot
    )
    sub.add_parser("status", help="Counts in the database").set_defaults(func=cmd_status)
    sub.add_parser("analyze", help="Print findings from collected data").set_defaults(func=cmd_analyze)
    return p


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
