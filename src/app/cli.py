import argparse
import sys
import warnings
from getpass import GetPassWarning, getpass

from cryptography.fernet import Fernet
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.admin import write_admin_secret
from app.db.connection import connect_database
from app.db.models import BotConfiguration
from app.services.admin import InvalidAdminSecret, hash_admin_secret
from app.services.onboarding import (
    EXAMPLE_PUBLIC_URL,
    OnboardingError,
    current_configuration,
    save_configuration,
    validate_public_url,
)
from app.utils.Settings import APP_PASSWORD_FILE, APP_ROLE, ConfigurationError, database_url
from common.telegram import TelegramError, validate_bot


def _print_status(config: BotConfiguration | None) -> None:
    if config is None:
        print("Бот ещё не настроен. Запустите tgtree init.")
        return
    print("Настройки сохранены.")
    print(f"Экран  {config.public_url}")
    print(f"Бот    https://t.me/{config.username}")


def _read_hidden(prompt: str) -> str:
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        return getpass(prompt).strip()


def run_configuration(
    engine: Engine, command: str, address: str | None = None, *,
    cipher: Fernet | None = None, ask_token: bool = False,
) -> None:
    current = current_configuration(engine)
    if command == "status":
        _print_status(current)
        return
    if command == "init" and current is not None:
        raise OnboardingError("Бот уже настроен. Для изменения используйте tgtree configure.")
    if command == "admin-secret":
        if current is None:
            raise OnboardingError("Сначала настройте бота через tgtree init.")
        secret_hash = hash_admin_secret(_read_hidden("Новое секретное слово для /admin: "))
        with Session(engine) as session, session.begin():
            write_admin_secret(session, secret_hash)
        print("Секретное слово сохранено.")
        return
    if command == "configure" and current is None:
        raise OnboardingError("Сначала настройте бота через tgtree init.")

    new_bot = None
    if command == "init" or address is None or ask_token:
        prompt = "Токен от BotFather: " if current is None else "Новый токен (Enter — оставить текущий): "
        token = _read_hidden(prompt)
        if not token and current is None:
            raise OnboardingError("Токен обязателен. Запустите tgtree init ещё раз.")
        new_bot = (validate_bot(token), token) if token else None
    if address is None:
        if current is None:
            address = input(f"Адрес экрана в вашей сети (например {EXAMPLE_PUBLIC_URL}): ").strip()
        else:
            address = input(f"Адрес экрана [{current.public_url}]: ").strip() or current.public_url
    public_url = validate_public_url(address)
    if current is not None and new_bot is None and public_url == current.public_url:
        print("Настройки не изменились.")
        return
    secret_hash = None
    if current is None:
        secret = _read_hidden("Секретное слово для /admin (Enter — admin): ")
        secret_hash = hash_admin_secret(secret or "admin")
    _print_status(save_configuration(engine, current, public_url, new_bot, secret_hash, cipher))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tgtree", description="Настройка Telegram Tree")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="первичная настройка бота и адреса экрана")
    init.add_argument("--public-url", help="использовать адрес экрана, уже выбранный на хосте")
    commands.add_parser("status", help="показать сохранённые настройки")
    commands.add_parser("admin-secret", help="установить или сменить секретное слово для /admin")
    configure = commands.add_parser("configure", help="изменить токен или адрес экрана")
    configure.add_argument("--public-url", help="сохранить новый адрес без запроса токена")
    args = parser.parse_args(argv)
    try:
        engine = connect_database(database_url(APP_ROLE, APP_PASSWORD_FILE))
        try:
            run_configuration(engine, args.command, getattr(args, "public_url", None))
        finally:
            engine.dispose()
    except (EOFError, KeyboardInterrupt):
        print("\nНастройка отменена.", file=sys.stderr)
        return 130
    except GetPassWarning:
        print("Для скрытого ввода запустите команду в интерактивном терминале.", file=sys.stderr)
        return 1
    except (InvalidAdminSecret, OnboardingError, TelegramError, ConfigurationError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print("Не удалось обратиться к настройкам в PostgreSQL. Проверьте состояние Compose.", file=sys.stderr)
        return 1
    return 0
