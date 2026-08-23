from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "analytics.db"
ENV_PATH = ROOT / ".env"
CREATORS_YAML = CONFIG_DIR / "creators.yaml"
