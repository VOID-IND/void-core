"""Standalone process for the hosted PostgreSQL build queue."""

import asyncio
import logging
import os
import signal

from sqlalchemy import text

from src.api.v1.app_registry import PLATFORM_API_VERSION
from src.core.config import settings
from src.core.database import async_session_maker, engine
from src.services.build_queue import HOSTED_BUILD_QUEUE, build_worker_loop
from src.services.github_marketplace import GitHubSourceVerifier

logger = logging.getLogger(__name__)


async def main() -> None:
    if not (settings.hosted_extension_platform and settings.github_builds_available and os.getenv("DATABASE_URL")):
        raise SystemExit("Configure the hosted build flags, HTTPS frontend origin, and DATABASE_URL.")

    try:
        async with async_session_maker() as db:
            if await db.scalar(text("SELECT to_regclass('publisher_build_logs')")) is None:
                raise SystemExit("The build worker requires migration 0022_build_logs.")
        worker = asyncio.create_task(build_worker_loop(
            async_session_maker, GitHubSourceVerifier(), PLATFORM_API_VERSION, queue_name=HOSTED_BUILD_QUEUE,
        ))
        loop = asyncio.get_running_loop()
        signals = (signal.SIGTERM, signal.SIGINT)
        for stop_signal in signals:
            loop.add_signal_handler(stop_signal, worker.cancel)
        logger.info("Hosted GitHub build worker started")
        try:
            await worker
        except asyncio.CancelledError:
            logger.info("Hosted GitHub build worker stopped")
        finally:
            for stop_signal in signals:
                loop.remove_signal_handler(stop_signal)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
