import logging
import re
from hashlib import sha256
from uuid import UUID

from aiogram import Bot
from aiogram.types import CallbackQuery, ForceReply, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.services.application import SettingsRejected, TreeApplication
from bot.services.chat import CHAT_ERRORS, TelegramChat
from common.moderation import ModerationMenu
from common.scene_settings import SETTING_RANGES, AdminAccess, RoomChange, RoomScene, SceneSettings, Setting, SettingChange


logger = logging.getLogger(__name__)
SECRET_PROMPT = "Ответьте на это сообщение секретным словом для /admin."
WRONG_SECRET_PROMPT = f"Секретное слово не совпало.\n\n{SECRET_PROMPT}"
SETTING_BUTTON = re.compile(r"admin:([a-z_]{1,24}):([0-9]{1,3}):([0-9]{1,3})")
ROOM_BUTTON = re.compile(r"admin:room:([a-z_]{1,16}):([a-z_]{1,16})")
REMOVE_BUTTON = re.compile(r"admin:remove:([a-f0-9]{32})")
OPEN_MODERATION = "admin:moderation:open"
CLOSE_MODERATION = "admin:moderation:close"
ROOM_LABELS = {
    RoomScene.SOVIET: "Советская квартира",
    RoomScene.MODERN: "Современная квартира",
}
LABELS = {
    Setting.CAPACITY: ("Лимит шариков", "Лимит", ""),
    Setting.WIND: ("Сила ветра", "Ветер", "%"),
    Setting.GUST: ("Сила порывов", "Порывы", "%"),
    Setting.CHAOS: ("Хаотичность ветра", "Хаос", "%"),
    Setting.PLAYBACK: ("Видео одновременно", "Видео", ""),
}
ADMIN_ERRORS = {
    "admin_required": "Доступно администраторам. Откройте /admin.",
    "capacity_occupied": "На ёлке уже больше шариков. Освободите места перед снижением лимита.",
    "setting_changed": "Значение уже изменилось. Меню обновлено.",
    "setting_out_of_range": "Такое значение недоступно.",
    "moderation_expired": "Режим завершён. Откройте /admin и снова нажмите «Снять шарики».",
    "idempotency_key_conflict": "Эта команда уже использована. Обновите список.",
}


def _settings_menu(settings: SceneSettings) -> tuple[str, InlineKeyboardMarkup]:
    lines = ["Настройки ёлки"]
    keyboard = []
    for setting, (label, short_label, suffix) in LABELS.items():
        value = getattr(settings, setting.value)
        limits = SETTING_RANGES[setting]
        lines.append(f"{label} · {value}{suffix}")
        row = []
        for symbol, target in (
            ("−", max(limits.minimum, value - limits.step)),
            ("+", min(limits.maximum, value + limits.step)),
        ):
            if target != value:
                row.append(InlineKeyboardButton(
                    text=f"{symbol} {short_label}",
                    callback_data=f"admin:{setting.value}:{value}:{target}",
                ))
        keyboard.append(row)
    lines.append(f"Фон · {ROOM_LABELS[settings.room]}")
    keyboard.extend([
        [InlineKeyboardButton(
            text=f"✓ {label}" if room == settings.room else label,
            callback_data=f"admin:room:{settings.room}:{room}",
        )]
        for room, label in ROOM_LABELS.items()
    ])
    keyboard.append([InlineKeyboardButton(text="Снять шарики", callback_data=OPEN_MODERATION)])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=keyboard)


def _moderation_view(menu: ModerationMenu) -> tuple[str, InlineKeyboardMarkup]:
    buttons = [
        InlineKeyboardButton(text=f"№ {item.slot_id}", callback_data=f"admin:remove:{item.media_id.hex}")
        for item in menu.ornaments
    ]
    keyboard = [buttons[index:index + 4] for index in range(0, len(buttons), 4)]
    keyboard.append([
        InlineKeyboardButton(text="Обновить список", callback_data=OPEN_MODERATION),
        InlineKeyboardButton(text="Готово", callback_data=CLOSE_MODERATION),
    ])
    instructions = "Нажмите номер шарика, чтобы снять его." if buttons else "На ёлке пока нет шариков."
    return f"Снять шарики\n\n{instructions}", InlineKeyboardMarkup(inline_keyboard=keyboard)


def _read_button(data: str) -> SettingChange | RoomChange | None:
    room = ROOM_BUTTON.fullmatch(data)
    if room is not None and room[1] in RoomScene and room[2] in RoomScene:
        return RoomChange(setting="room", expected=RoomScene(room[1]), value=RoomScene(room[2]))
    action = SETTING_BUTTON.fullmatch(data)
    if action is not None and action[1] in Setting:
        return SettingChange(setting=Setting(action[1]), expected=int(action[2]), value=int(action[3]))
    return None


class AdminHandlers(TelegramChat):
    def __init__(self, telegram: Bot, tree: TreeApplication, bot_id: int):
        super().__init__(telegram)
        self.tree = tree
        self.bot_id = bot_id

    async def open(self, owner: int) -> None:
        access = await self.tree.admin_access(owner)
        if access.settings is not None:
            await self.tree.set_moderation(owner, False)
        await self._show_access(owner, access)

    def is_secret_reply(self, message: Message) -> bool:
        prompt = message.reply_to_message
        return (
            message.text is not None and prompt is not None and prompt.from_user is not None
            and prompt.from_user.id == self.bot_id and prompt.text in {SECRET_PROMPT, WRONG_SECRET_PROMPT}
        )

    async def claim(self, message: Message) -> None:
        owner = message.chat.id
        access = await self.tree.claim_admin(owner, message.text)
        try:
            await self.telegram.delete_message(owner, message.message_id)
        except CHAT_ERRORS as error:
            logger.debug("Telegram не удалил сообщение с секретным словом (%s)", type(error).__name__)
        await self._show_access(owner, access)

    async def _show_access(self, owner: int, access: AdminAccess) -> None:
        if access.settings is not None:
            await self.reply(owner, *_settings_menu(access.settings))
        elif access.status == "disabled":
            await self.reply(owner, "Секретное слово ещё не задано. Владелец может установить его на сервере.")
        elif access.status == "try_later":
            await self.reply(owner, "Слишком много попыток. Попробуйте через несколько минут через /admin.")
        else:
            prompt = WRONG_SECRET_PROMPT if access.status == "wrong_secret" else SECRET_PROMPT
            await self.reply(owner, prompt, ForceReply(force_reply=True))

    async def change(self, query: CallbackQuery) -> None:
        data = query.data or ""
        if data in (OPEN_MODERATION, CLOSE_MODERATION) or REMOVE_BUTTON.fullmatch(data):
            await self.moderate(query, data)
            return
        change = _read_button(data)
        if change is None:
            await self.answer(query, "Эта кнопка недоступна.")
            return
        owner = query.from_user.id
        try:
            settings = await self.tree.change_setting(owner, change)
        except SettingsRejected as error:
            code = str(error)
            await self.answer(query, ADMIN_ERRORS.get(code, "Не удалось изменить настройку."))
            if code == "setting_changed":
                access = await self.tree.admin_access(owner)
                if access.settings is not None:
                    await self._edit_menu(query, *_settings_menu(access.settings))
            return
        await self.answer(query, "Настройки сохранены.")
        await self._edit_menu(query, *_settings_menu(settings))

    async def moderate(self, query: CallbackQuery, data: str) -> None:
        owner = query.from_user.id
        try:
            if data == CLOSE_MODERATION:
                await self.tree.set_moderation(owner, False)
                access = await self.tree.admin_access(owner)
                if access.settings is not None:
                    await self._edit_menu(query, *_settings_menu(access.settings))
                await self.answer(query)
                return
            if data == OPEN_MODERATION:
                menu = await self.tree.set_moderation(owner, True)
                feedback = None
            else:
                media_id = UUID(hex=data.removeprefix("admin:remove:"))
                event_id = sha256(query.id.encode("utf-8")).hexdigest()
                key = f"admin-remove:{self.bot_id}:{event_id}"
                result = await self.tree.moderate_ornament(owner, media_id, key)
                feedback = (
                    f"Шарик № {result.slot_id} снят." if result.outcome == "applied"
                    else "Этот шарик уже заменён или снят."
                )
                menu = await self.tree.moderation_menu(owner)
        except SettingsRejected as error:
            await self.answer(query, ADMIN_ERRORS.get(str(error), "Не удалось снять шарик."))
            return
        await self.answer(query, feedback)
        await self._edit_menu(query, *_moderation_view(menu))

    async def _edit_menu(self, query: CallbackQuery, text: str, markup: InlineKeyboardMarkup) -> None:
        try:
            await self.telegram.edit_message_text(
                text, chat_id=query.from_user.id, message_id=query.message.message_id, reply_markup=markup,
            )
        except CHAT_ERRORS as error:
            logger.debug("Telegram не обновил меню (%s)", type(error).__name__)
