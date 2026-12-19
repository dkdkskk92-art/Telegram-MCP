import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.config import settings
from app.database import Database
from app.handlers import router
from app.services.ai_client import AIClient


async def main() -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is not configured. Copy .env.example to .env and set it.")
    if not settings.omniroute_api_key:
        raise RuntimeError("OMNIROUTE_API_KEY is not configured.")

    db = Database(settings.database_path)
    await db.initialize()
    ai = AIClient()
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp["db"] = db
    dp["ai"] = ai
    dp.include_router(router)

    try:
        await bot.delete_webhook(drop_pending_updates=False)
        await dp.start_polling(bot)
    finally:
        await ai.close()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
