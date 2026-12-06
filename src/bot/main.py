import asyncio
import logging
import signal

from aiohttp import ClientSession

from bot.services.application import TreeApplication
from bot.services.polling import poll
from bot.utils.logger import configure_logging
from bot.utils.Settings import ConfigurationError, load_internal_token


async def main() -> None:
    configure_logging()
    logger = logging.getLogger(__name__)
    try:
        token = load_internal_token()
    except ConfigurationError as error:
        logger.error("%s", error)
        raise SystemExit(1) from None
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, task.cancel)
    try:
        async with ClientSession() as session:
            await poll(TreeApplication(session, token))
    except asyncio.CancelledError:
        logger.info("Приём событий Telegram остановлен")


if __name__ == "__main__":
    asyncio.run(main())
