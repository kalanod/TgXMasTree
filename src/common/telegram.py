import http.client
import json
import re
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


API_URL = "https://api.telegram.org"


class TelegramError(RuntimeError):
    pass


class InvalidBotToken(TelegramError):
    pass


class TelegramUnavailable(TelegramError):
    pass


class ActiveWebhook(TelegramError):
    pass


@dataclass(frozen=True)
class BotIdentity:
    id: int
    username: str


def _call(token: str, method: str) -> dict:
    if len(token) > 256 or not re.fullmatch(r"[1-9][0-9]*:[A-Za-z0-9_-]+", token):
        raise InvalidBotToken("Введите токен, полученный у BotFather.")
    try:
        with urlopen(f"{API_URL}/bot{token}/{method}", timeout=5) as response:
            data = json.load(response)
    except HTTPError as error:
        error.close()
        if error.code in (401, 404):
            raise InvalidBotToken("Telegram отклонил токен. Проверьте его в BotFather.") from None
        raise TelegramUnavailable("Telegram Bot API сейчас недоступен. Повторите попытку.") from None
    except (URLError, OSError, http.client.HTTPException, ValueError):
        raise TelegramUnavailable("Telegram Bot API сейчас недоступен. Повторите попытку.") from None

    if not isinstance(data, dict) or data.get("ok") is not True:
        raise TelegramUnavailable("Telegram вернул неожиданный ответ.")
    result = data.get("result")
    if not isinstance(result, dict):
        raise TelegramUnavailable("Telegram вернул неожиданный ответ.")
    return result


def get_bot(token: str) -> BotIdentity:
    result = _call(token, "getMe")
    bot_id = result.get("id")
    username = result.get("username")
    if (
        type(bot_id) is not int
        or not 0 < bot_id < 2**63
        or not isinstance(username, str)
        or not re.fullmatch(r"[A-Za-z0-9_]{1,32}", username)
    ):
        raise TelegramUnavailable("Telegram не вернул идентификатор или имя бота.")
    return BotIdentity(bot_id, username)


def validate_bot(token: str) -> BotIdentity:
    identity = get_bot(token)
    webhook_url = _call(token, "getWebhookInfo").get("url")
    if not isinstance(webhook_url, str):
        raise TelegramUnavailable("Telegram не вернул состояние webhook.")
    if webhook_url:
        raise ActiveWebhook("У бота настроен webhook. Отключите его в прежнем приложении или выберите другого бота.")
    return identity
