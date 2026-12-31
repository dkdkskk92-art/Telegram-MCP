import asyncio
import logging

from aiogram import Bot, Dispatcher

from app.config import load_settings
from app.db import Database
from app.handlers import register_handlers


async def main():
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    db = Database(settings.database_url)
    db.init()

    bot = Bot(settings.bot_token)
    dp = Dispatcher()
    dp.include_router(register_handlers(db, settings))

    logging.info("Amina | payments starting")
    try:
        await bot.delete_webhook(drop_pending_updates=False)
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
