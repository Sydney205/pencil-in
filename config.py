"""Central configuration loaded from environment variables (and a local .env file)."""

from __future__ import annotations

import os
import re
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _clean(name: str, default: str = "") -> str:
    """Env value without surrounding whitespace or quotes. Hosting dashboards keep quotes
    that people paste in ("abc" stays "abc" with the quotes), which breaks tokens."""
    value = (os.getenv(name) or default).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1].strip()
    return value


def _int_set(raw: str | None) -> set[int]:
    ids: set[int] = set()
    for part in (raw or "").split(","):
        part = part.strip()
        if part:
            try:
                ids.add(int(part))
            except ValueError:
                raise ValueError(f"ADMIN_USER_IDS contains a non-numeric value: {part!r}") from None
    return ids


# --- Google Calendar ---
GOOGLE_CREDENTIALS_JSON = os.getenv("GOOGLE_CREDENTIALS_JSON", "").strip()
GOOGLE_CREDENTIALS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE", "service_account.json")
CALENDAR_ID = os.getenv("CALENDAR_ID", "").strip()
DEFAULT_TIMEZONE = os.getenv("DEFAULT_TIMEZONE", "Africa/Lagos").strip() or "Africa/Lagos"
TZ = ZoneInfo(DEFAULT_TIMEZONE)
DEFAULT_DURATION_MINUTES = int(os.getenv("DEFAULT_DURATION_MINUTES", "60"))

# --- Telegram ---
TELEGRAM_BOT_TOKEN = _clean("TELEGRAM_BOT_TOKEN")
ADMIN_USER_IDS = _int_set(os.getenv("ADMIN_USER_IDS"))
TELEGRAM_WEBHOOK_SECRET = _clean("TELEGRAM_WEBHOOK_SECRET")
# Telegram only accepts 1-256 characters from A-Z a-z 0-9 _ - for the webhook secret.
WEBHOOK_SECRET_OK = bool(re.fullmatch(r"[A-Za-z0-9_-]{1,256}", TELEGRAM_WEBHOOK_SECRET or "x"))
# Public base URL of the deployed app, e.g. https://pencil-in.pxxlspace.cv
# When set (and not polling), the webhook is registered automatically on startup.
PUBLIC_BASE_URL = (
    os.getenv("PUBLIC_BASE_URL")
    or os.getenv("RENDER_EXTERNAL_URL")  # provided automatically by Render
    or ""
).strip().rstrip("/")
RUN_POLLING = _bool("RUN_POLLING", False)
# Polling with a token that already has a webhook would silently take messages away from the
# deployed bot, so startup refuses unless this is explicitly set to true.
FORCE_POLLING = _bool("FORCE_POLLING", False)
# Quiet mode: the bot still syncs Live classes but never posts in group chats.
# This is the starting value; it can be flipped at runtime (web UI or /quiet).
BOT_QUIET_MODE = _bool("BOT_QUIET_MODE", False)
BOT_STATE_FILE = os.getenv("BOT_STATE_FILE", "bot_state.json").strip() or "bot_state.json"

# --- Web UI ---
WEB_UI_PASSWORD = os.getenv("WEB_UI_PASSWORD", "")

# --- New-event push notifications (optional; see README) ---
# A VAPID key pair: the public key is shared with browsers, the private key signs pushes.
VAPID_PUBLIC_KEY = _clean("VAPID_PUBLIC_KEY")
VAPID_PRIVATE_KEY = _clean("VAPID_PRIVATE_KEY")
# Where subscriptions are kept. Empty: a private calendar the service account creates itself.
PUSH_STORE_CALENDAR_ID = os.getenv("PUSH_STORE_CALENDAR_ID", "").strip()
PUSH_ENABLED = bool(VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY)
