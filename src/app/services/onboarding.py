from ipaddress import IPv6Address, ip_address

from cryptography.fernet import Fernet
from pydantic import HttpUrl, ValidationError
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.admin import write_admin_secret
from app.db.connection import write_session
from app.db.models import BotConfiguration
from app.db.repository import read_bot_configuration, write_bot_configuration
from app.utils.encryption import decrypt, encrypt
from common.telegram import BotIdentity


EXAMPLE_PUBLIC_URL = "http://192.168.1.10:8080/"


class OnboardingError(RuntimeError):
    pass


def validate_public_url(value: str) -> str:
    try:
        url = HttpUrl(value)
    except ValidationError:
        raise OnboardingError(f"Укажите полный адрес экрана, например {EXAMPLE_PUBLIC_URL}.") from None
    if (
        any(character.isspace() or ord(character) < 32 for character in value)
        or "\\" in value
        or url.username is not None
        or url.password is not None
        or url.query is not None
        or url.fragment is not None
    ):
        raise OnboardingError("Укажите адрес HTTP или HTTPS без логина, параметров и фрагмента.")
    host = (url.host or "").lower().rstrip(".").strip("[]")
    try:
        address = ip_address(host)
    except ValueError:
        local_only = host == "localhost" or host.endswith(".localhost")
    else:
        if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        local_only = address.is_loopback or address.is_unspecified
    if local_only:
        raise OnboardingError("Укажите IP компьютера в локальной сети или доступный участникам домен.")
    return str(url)


def current_configuration(engine: Engine) -> BotConfiguration | None:
    with Session(engine) as session:
        return read_bot_configuration(session)


def save_configuration(
    engine: Engine,
    current: BotConfiguration | None,
    public_url: str,
    new_bot: tuple[BotIdentity, str] | None,
    admin_secret_hash: bytes | None = None,
    cipher: Fernet | None = None,
) -> BotConfiguration:
    if new_bot is None:
        if current is None:
            raise OnboardingError("Сначала настройте бота через tgtree init.")
        telegram_id = current.telegram_id
        username = current.username
        token = current.encrypted_token
    else:
        identity, raw_token = new_bot
        telegram_id = identity.id
        username = identity.username
        token = (cipher.encrypt if cipher else encrypt)(raw_token.encode("ascii"))

    config = BotConfiguration(
        revision=1 if current is None else current.revision + 1,
        telegram_id=telegram_id,
        username=username,
        public_url=public_url,
        encrypted_token=token,
    )
    with write_session(engine) as session:
        if not write_bot_configuration(session, config):
            raise OnboardingError("Настройки изменились в другом сеансе. Запустите команду ещё раз.")
        if admin_secret_hash is not None:
            write_admin_secret(session, admin_secret_hash)
    return config


def configuration_token(config: BotConfiguration, cipher: Fernet | None = None) -> str:
    return (cipher.decrypt if cipher else decrypt)(config.encrypted_token).decode("ascii")
