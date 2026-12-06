import asyncio
import logging
from collections.abc import Callable

from aiogram import Bot
from aiogram.exceptions import ClientDecodeError, TelegramAPIError, TelegramRetryAfter
from aiogram.utils.token import TokenValidationError
from aiohttp import ClientError

from bot.services.application import ApplicationUnavailable, RuntimeConfiguration, TreeApplication
from bot.services.ornaments import OrnamentHandlers


logger = logging.getLogger(__name__)


async def poll(tree: TreeApplication, make_bot: Callable[[str], Bot] = Bot) -> None:
    config: RuntimeConfiguration | None = None
    telegram: Bot | None = None
    offset: int | None = None
    notified: int | None = None
    delay = 1
    last_error = None
    logger.info("Ожидание конфигурации бота")
    try:
        while True:
            try:
                new_config = await tree.configuration(config.revision if config else 0)
                if new_config is not None:
                    token = new_config.token.get_secret_value()
                    if config is None or new_config.token != config.token:
                        candidate = make_bot(token)
                        try:
                            identity = await candidate.get_me(request_timeout=8)
                            if identity.id != new_config.telegram_id:
                                raise ApplicationUnavailable("Telegram вернул другой идентификатор бота.")
                        except BaseException:
                            await candidate.session.close()
                            raise
                        if telegram is not None:
                            await telegram.session.close()
                        telegram = candidate
                        logger.info("Бот @%s подключён к Telegram", identity.username)
                    if config is None or config.telegram_id != new_config.telegram_id:
                        offset = None
                        notified = None
                    config = new_config
                if telegram is None or config is None:
                    await asyncio.sleep(2)
                    continue

                updates = await telegram.get_updates(
                    offset=offset, allowed_updates=["message", "callback_query"],
                    timeout=8, request_timeout=16,
                )
                if not updates:
                    offset = None
                handlers = OrnamentHandlers(telegram, tree, config)
                for update in updates:
                    try:
                        await handlers.handle(update)
                    except ApplicationUnavailable:
                        if notified != update.update_id:
                            await handlers.notify_deferred(update)
                            notified = update.update_id
                        raise
                    offset = update.update_id + 1
                    notified = None
                delay = 1
                last_error = None
            except TelegramRetryAfter as error:
                logger.warning("Telegram попросил уменьшить частоту запросов")
                await asyncio.sleep(error.retry_after)
            except (
                ApplicationUnavailable, TelegramAPIError, ClientDecodeError,
                TokenValidationError, ClientError, TimeoutError,
            ) as error:
                reason = type(error).__name__
                if reason != last_error:
                    logger.warning("Приём событий временно прерван (%s)", reason)
                    last_error = reason
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
    finally:
        if telegram is not None:
            await telegram.session.close()
