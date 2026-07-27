import asyncio

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from loguru import logger

from src.application import hh_worker
from src.bot.middlewares.db import DbMiddleware
from src.bot.routers import group as group_router_module
from src.bot.routers import user as user_router_module
from src.config.logging import setup_logging
from src.config.settings import settings
from src.infrastructure.db.connection import close_pool, get_pool
from src.infrastructure.db.migrations import run_migrations
from src.infrastructure.db.repository import HHReplyRepository, UserSessionRepository
from src.infrastructure.hh.client import HHClient


async def main() -> None:
    setup_logging()
    logger.info("Starting hh-searcher bot")

    await run_migrations()
    logger.info("DB migrations done")

    pool = await get_pool()
    user_repo = UserSessionRepository(pool)
    hh_repo = HHReplyRepository(pool)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    dp.update.middleware(DbMiddleware(user_repo))
    dp.include_router(user_router_module.router)
    dp.include_router(group_router_module.router)

    hh = HHClient()
    logger.info("Bot started, polling...")

    try:
        await asyncio.gather(
            dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types()),
            hh_worker.run(hh, hh_repo),
        )
    finally:
        logger.info("Shutting down...")
        await hh.aclose()
        await close_pool()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
