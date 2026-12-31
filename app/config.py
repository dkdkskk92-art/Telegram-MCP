import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    bot_token: str
    database_url: str
    main_bot_url: str
    support_url: str
    log_level: str


def load_settings() -> Settings:
    token = os.getenv("BOT_TOKEN", "").strip()
    database_url = (
        os.getenv("AMINA_DATABASE_URL", "").strip()
        or os.getenv("AminaDatabase", "").strip()
    )
    if not token:
        raise RuntimeError("Не задан BOT_TOKEN.")
    if not database_url:
        raise RuntimeError("Не задан AMINA_DATABASE_URL (общая PostgreSQL AminaGame).")
    return Settings(
        bot_token=token,
        database_url=database_url,
        main_bot_url=os.getenv("MAIN_BOT_URL", "https://t.me/AminaGame").strip(),
        support_url=os.getenv("SUPPORT_URL", "https://t.me/AntonVodka").strip(),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
    )
