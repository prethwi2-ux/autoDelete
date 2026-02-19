import os
import sys
import datetime
from pathlib import Path
from dotenv import load_dotenv

# Load .env from the same directory as this file (works regardless of CWD)
_env_path = Path(__file__).parent / ".env"
load_dotenv(dotenv_path=_env_path, override=True)


def _require(key: str) -> str:
    """Return a required env variable or exit with a friendly error."""
    value = os.getenv(key)
    if not value:
        print(f"\n❌  Missing required variable: {key}")
        print(f"    Open '.env' in the bot folder and set {key}=<your_value>")
        print(f"    See '.env.example' for reference.\n")
        sys.exit(1)
    return value


def _require_int(key: str) -> int:
    raw = _require(key)
    try:
        return int(raw)
    except ValueError:
        print(f"\n❌  {key} must be an integer, got: {raw!r}")
        print(f"    Open '.env' and fix {key}=<your_numeric_id>\n")
        sys.exit(1)


BOT_TOKEN: str = _require("BOT_TOKEN")
OWNER_ID: int = _require_int("OWNER_ID")
LOG_CHANNEL: int = int(os.getenv("LOG_CHANNEL", "0"))

# Bot start time (for uptime calculation)
START_TIME: datetime.datetime = datetime.datetime.utcnow()

# Auto-delete defaults
DEFAULT_DELETE_DELAY: int = 60   # seconds
MAX_DELETE_DELAY: int = 86400    # 24 hours

# Broadcast throttle (messages/second)
BROADCAST_DELAY: float = 0.05

DB_PATH: str = "data/bot.db"
