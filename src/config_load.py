from __future__ import annotations

from pathlib import Path

import yaml

from .paths import CREATORS_YAML


def load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_creators() -> list[dict]:
    raw = load_yaml(CREATORS_YAML)
    rows: list[dict] = []
    for niche in ("tech", "fashion"):
        for item in raw.get(niche) or []:
            rows.append({**item, "niche": niche, "is_backup": False})
        for item in raw.get(f"{niche}_backup") or []:
            rows.append({**item, "niche": niche, "is_backup": True})
    return rows



