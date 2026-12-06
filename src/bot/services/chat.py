import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNotFound
from aiogram.types import CallbackQuery, ForceReply, InlineKeyboardMarkup, LinkPreviewOptions


logger = logging.getLogger(__name__)
CHAT_ERRORS = (TelegramForbiddenError, TelegramBadRequest, TelegramNotFound)


class TelegramChat:
    def __init__(self, telegram: Bot):
        self.telegram = telegram

    async def reply(
        self, chat: int, text: str, markup: ForceReply | InlineKeyboardMarkup | None = None,
    ) -> None:
        try:
            await self.telegram.send_message(
                chat, text, reply_markup=markup, link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
        except CHAT_ERRORS as error:
            logger.warning("Telegram не принял ответ (%s)", type(error).__name__)

    async def answer(self, query: CallbackQuery, text: str | None = None) -> None:
        try:
            await self.telegram.answer_callback_query(query.id, text=text)
        except CHAT_ERRORS as error:
            logger.debug("Telegram не принял ответ на кнопку (%s)", type(error).__name__)
