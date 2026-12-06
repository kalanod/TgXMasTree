import io
import re
from hashlib import sha256
from uuid import UUID

from aiogram import Bot
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramNotFound
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, Update, VideoNote
from aiohttp import ClientResponseError

from bot.services.admin import AdminHandlers
from bot.services.application import OrnamentRejected, RuntimeConfiguration, TreeApplication
from bot.services.chat import TelegramChat
from bot.services.compliments import choose_compliment


DOWNLOAD_LIMIT = 20_000_000
DELETE_DATA = re.compile(r"delete:([a-f0-9]{32})")
TOO_LARGE = "Кружок слишком большой. Запишите видео покороче."
SEND_AGAIN = "Не удалось скачать кружок из Telegram. Отправьте новый."
DEFERRED = "Ёлка временно недоступна. Я повторю попытку автоматически."


class CappedVideo(io.BytesIO):
    def write(self, data: bytes) -> int:
        if self.tell() + len(data) > DOWNLOAD_LIMIT:
            raise OrnamentRejected(TOO_LARGE)
        return super().write(data)


def _private_message(message: Message) -> bool:
    return (
        message.chat.type == ChatType.PRIVATE and message.from_user is not None
        and not message.from_user.is_bot and message.chat.id == message.from_user.id
    )


def _private_callback(query: CallbackQuery) -> bool:
    return (
        query.message is not None and query.message.chat.type == ChatType.PRIVATE
        and not query.from_user.is_bot and query.message.chat.id == query.from_user.id
    )


class OrnamentHandlers(TelegramChat):
    def __init__(self, telegram: Bot, tree: TreeApplication, config: RuntimeConfiguration):
        super().__init__(telegram)
        self.tree = tree
        self.config = config
        self.admin = AdminHandlers(telegram, tree, config.telegram_id)

    async def handle(self, update: Update) -> None:
        if update.message and _private_message(update.message):
            await self.message(update.message)
        elif update.callback_query:
            await self.callback(update.callback_query)

    async def notify_deferred(self, update: Update) -> None:
        if update.message and _private_message(update.message):
            await self.reply(update.message.chat.id, DEFERRED)
        elif update.callback_query and _private_callback(update.callback_query):
            query = update.callback_query
            await self.answer(query)
            await self.reply(query.from_user.id, DEFERRED)

    async def message(self, message: Message) -> None:
        owner = message.chat.id
        words = (message.text or "").split(maxsplit=1)
        command = words[0].lower().split("@", maxsplit=1)[0] if words else ""
        if self.admin.is_secret_reply(message):
            await self.admin.claim(message)
            return
        if command == "/admin":
            await self.admin.open(owner)
            return
        if command == "/start":
            await self.reply(
                owner,
                "Отправь кружочек и он сразу появится на ёлке как шарик, а новый кружок заменит предыдущий\n\n"
                f"Ёлка: {self.config.public_url}",
            )
            return
        if message.video_note is None:
            await self.reply(owner, "Пришлите видеосообщение-кружок из камеры Telegram.")
            return

        key = f"message:{self.config.telegram_id}:{owner}:{message.message_id}"
        try:
            result = await self.tree.upload_result(owner, key)
            if result is None:
                video = await self.download(message.video_note)
                result = await self.tree.upload(owner, key, video)
        except OrnamentRejected as error:
            await self.reply(owner, str(error))
            return
        if result.outcome == "tree_full":
            places = f"Все {result.capacity} места" if result.capacity else "Все места"
            await self.reply(owner, f"{places} на ёлке заняты. Новый шарик можно добавить, когда освободится место.")
            return
        if result.outcome != "applied" or result.media_id is None:
            await self.reply(owner, "Не удалось добавить шарик. Попробуйте ещё раз.")
            return
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Снять шарик", callback_data=f"delete:{result.media_id.hex}"),
        ]])
        await self.reply(owner, f"{choose_compliment()}\n\nШарик на ёлке!", keyboard)

    async def callback(self, query: CallbackQuery) -> None:
        if _private_callback(query) and (query.data or "").startswith("admin:"):
            await self.admin.change(query)
            return
        action = DELETE_DATA.fullmatch(query.data or "")
        if not action or not _private_callback(query):
            await self.answer(query, "Эта кнопка недоступна.")
            return
        owner = query.from_user.id
        event_id = sha256(query.id.encode("utf-8")).hexdigest()
        key = f"callback:{self.config.telegram_id}:{event_id}"
        try:
            result = await self.tree.delete(owner, key, UUID(hex=action[1]))
        except OrnamentRejected as error:
            text = str(error)
        else:
            text = "Шарик снят с ёлки." if result.outcome == "applied" else "Этот шарик уже заменён или снят."
        await self.answer(query)
        await self.reply(owner, text)

    async def download(self, note: VideoNote) -> bytes:
        if note.file_size is not None and note.file_size > DOWNLOAD_LIMIT:
            raise OrnamentRejected(TOO_LARGE)
        try:
            file = await self.telegram.get_file(note.file_id)
            if not file.file_path:
                raise OrnamentRejected(SEND_AGAIN)
            if file.file_size is not None and file.file_size > DOWNLOAD_LIMIT:
                raise OrnamentRejected(TOO_LARGE)
            with CappedVideo() as video:
                await self.telegram.download_file(file.file_path, destination=video, timeout=30)
                data = video.getvalue()
                if not data:
                    raise OrnamentRejected(SEND_AGAIN)
                return data
        except (TelegramBadRequest, TelegramNotFound):
            raise OrnamentRejected(SEND_AGAIN) from None
        except ClientResponseError as error:
            if error.status in (400, 404, 410):
                raise OrnamentRejected(SEND_AGAIN) from None
            raise

