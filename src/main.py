import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.api.webhooks import router as webhooks_router
from src.bot.handlers import accounts, billing, demo, excel, onboarding, report, start
from src.bot.middlewares.db import DbSessionMiddleware
from src.bot.middlewares.subscription import SubscriptionCheckMiddleware
from src.config import Settings, get_settings
from src.core.logging import configure_logging
from src.db.session import build_engine, build_sessionmaker
from src.scheduler import lifespan_scheduler


def build_dispatcher(session_factory: async_sessionmaker[AsyncSession]) -> Dispatcher:
    dp = Dispatcher()
    dp.update.outer_middleware(DbSessionMiddleware(session_factory))
    dp.update.outer_middleware(SubscriptionCheckMiddleware(session_factory))
    dp.include_router(start.router)
    dp.include_router(demo.router)
    dp.include_router(billing.router)
    dp.include_router(onboarding.router)
    dp.include_router(accounts.router)
    dp.include_router(excel.router)
    dp.include_router(report.router)
    return dp


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(resolved.log_level, json_logs=resolved.is_prod)
        engine = build_engine(resolved.database_url)
        session_factory = build_sessionmaker(engine)
        bot = Bot(
            token=resolved.bot_token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        dp = build_dispatcher(session_factory)

        app.state.bot = bot
        app.state.dp = dp
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.settings = resolved

        polling_task: asyncio.Task[None] | None = None
        scheduler_cm: Any = None
        if resolved.env.lower() != "test":
            polling_task = asyncio.create_task(dp.start_polling(bot))
            scheduler_cm = lifespan_scheduler(session_factory, bot, resolved)
            await scheduler_cm.__aenter__()

        try:
            yield
        finally:
            if scheduler_cm is not None:
                await scheduler_cm.__aexit__(None, None, None)
            if polling_task is not None:
                polling_task.cancel()
                try:
                    await polling_task
                except asyncio.CancelledError:
                    pass
            await bot.session.close()
            await engine.dispose()

    app = FastAPI(title="Ozon Profit Guard", lifespan=lifespan)
    app.include_router(webhooks_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


async def run_polling() -> None:
    """Entrypoint: `uv run python -m src.main`."""
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=settings.is_prod)
    engine = build_engine(settings.database_url)
    session_factory = build_sessionmaker(engine)
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = build_dispatcher(session_factory)
    scheduler = None
    try:
        async with lifespan_scheduler(session_factory, bot, settings) as sched:
            scheduler = sched
            await dp.start_polling(bot)
    finally:
        _ = scheduler
        await bot.session.close()
        await engine.dispose()


def main() -> None:
    asyncio.run(run_polling())


if __name__ == "__main__":
    main()
else:
    # ASGI entry for uvicorn: `uvicorn src.main:app`
    app: FastAPI = create_app()
