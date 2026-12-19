import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    bot_token: str = os.getenv("BOT_TOKEN", "").strip()
    admin_ids: frozenset[int] = frozenset(
        int(item.strip()) for item in os.getenv("ADMIN_IDS", "").split(",")
        if item.strip().isdigit()
    )
    omniroute_base_url: str = os.getenv(
        "OMNIROUTE_BASE_URL", "http://127.0.0.1:20128/v1"
    ).strip().rstrip("/")
    omniroute_api_key: str = os.getenv("OMNIROUTE_API_KEY", "").strip()
    default_model: str = os.getenv("DEFAULT_MODEL", "auto").strip() or "auto"
    database_path: str = os.getenv("DATABASE_PATH", "data/amina.sqlite3").strip()
    context_messages: int = max(2, min(_int_env("CONTEXT_MESSAGES", 20), 60))
    max_reply_chars: int = max(500, min(_int_env("MAX_REPLY_CHARS", 3900), 4000))
    request_timeout: int = max(15, min(_int_env("REQUEST_TIMEOUT", 90), 240))
    log_level: str = os.getenv("LOG_LEVEL", "INFO")


settings = Settings()
Path(settings.database_path).parent.mkdir(parents=True, exist_ok=True)
