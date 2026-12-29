from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "app.db"

DHAKA_TZ = ZoneInfo("Asia/Dhaka")
OPENING_DATE = date(2026, 12, 28)
OPENING_DATE_STR = OPENING_DATE.isoformat()

SESSION_COOKIE_NAME = "aci_yamaha_session"
SESSION_TTL_DAYS = 14


def get_db_path() -> Path:
    raw = os.environ.get("APP_DB_PATH", "").strip()
    if raw:
        return Path(raw).resolve()
    return DEFAULT_DB_PATH


def use_secure_cookies() -> bool:
    return os.environ.get("APP_SECURE_COOKIES", "").strip().lower() in {"1", "true", "yes"}
