import argparse
import asyncio
import msvcrt
import os
import sys
import webbrowser
from contextlib import asynccontextmanager, contextmanager
from getpass import GetPassWarning
from ipaddress import IPv4Address
from pathlib import Path
from secrets import token_urlsafe
from shutil import which
from urllib.parse import urlsplit

import uvicorn
from aiohttp import ClientSession
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.exc import SQLAlchemyError

from app.cli import run_configuration
from app.db.connection import connect_sqlite
from app.db.portable import prepare_database
from app.main import create_app, serve_resources
from app.services.admin import InvalidAdminSecret
from app.services.media_storage import FileMediaStorage
from app.services.onboarding import OnboardingError, current_configuration, save_configuration
from bot.services.application import TreeApplication
from bot.services.polling import poll
from common.host_network import DEFAULT_PORT, SetupError, choose_port, lan_addresses, listen_port, select_address
from common.telegram import TelegramError


def load_cipher(data: Path, configured: bool) -> Fernet:
    key = data / "token.key"
    if not key.exists():
        if configured:
            raise SetupError("Не найден token.key. Восстановите файл вместе с базой из резервной копии.")
        key.write_bytes(Fernet.generate_key())
    try:
        return Fernet(key.read_bytes())
    except ValueError:
        raise SetupError("Файл token.key повреждён.") from None


@contextmanager
def exclusive_run(data: Path):
    with (data / "instance.lock").open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SetupError("Ёлка уже запущена. Остановите её перед повторным запуском или настройкой.") from None
        yield


def find_video_tools() -> None:
    if getattr(sys, "frozen", False):
        bundled = Path(sys.executable).parent / "media-tools"
        os.environ["PATH"] = str(bundled) + os.pathsep + os.environ.get("PATH", "")
    if not (which("ffmpeg") and which("ffprobe")):
        raise SetupError("Не найдены FFmpeg и FFprobe. Распакуйте ZIP целиком.")


def network_url(default_port: int = DEFAULT_PORT) -> str:
    address = select_address(lan_addresses())
    return f"http://{address}:{choose_port(default_port)}/"


async def serve(engine, data: Path, listener, public_url: str, cipher: Fernet, open_browser: bool) -> None:
    token = token_urlsafe(32)
    storage = FileMediaStorage(data / "media")

    @asynccontextmanager
    async def lifespan(app):
        async with serve_resources(app, engine, storage, token, cipher):
            yield

    server = uvicorn.Server(uvicorn.Config(
        create_app(lifespan), loop="asyncio", http="h11", ws="websockets-sansio", lifespan="on", access_log=False,
    ))
    server_task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        while not server.started and not server_task.done():
            await asyncio.sleep(.05)
        if not server.started:
            await server_task
            raise SetupError("Не удалось запустить веб-сервер.")
        local_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        print(f"Ёлка для гостей: {public_url}\nОстановить ёлку: Ctrl+C", flush=True)
        if open_browser:
            await asyncio.to_thread(webbrowser.open, local_url)
        async with ClientSession() as http:
            bot = asyncio.create_task(poll(TreeApplication(http, token, local_url)))
            try:
                done, _ = await asyncio.wait((server_task, bot), return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                bot.cancel()
                await asyncio.gather(bot, return_exceptions=True)
    finally:
        server.should_exit = True
        await asyncio.gather(server_task, return_exceptions=True)


def run_tree(engine, data: Path, cipher: Fernet, open_browser: bool) -> None:
    find_video_tools()
    current = current_configuration(engine)
    if current is None:
        run_configuration(engine, "init", network_url(), cipher=cipher)
        current = current_configuration(engine)
    url = urlsplit(current.public_url)
    port = url.port or 80
    available = lan_addresses()
    address = IPv4Address(url.hostname)
    if address not in available:
        address = select_address(available)
    while True:
        try:
            listener = listen_port(port)
            break
        except OSError:
            print(f"Порт {port} занят или недоступен. Выберите другой.")
            port = choose_port()
    with listener:
        public_url = f"http://{address}:{port}/"
        if public_url != current.public_url:
            config = save_configuration(engine, current, public_url, None)
            public_url = config.public_url
        asyncio.run(serve(engine, data, listener, public_url, cipher, open_browser))


def main() -> int:
    parser = argparse.ArgumentParser(prog="tgtree", description="Новогодняя ёлка для Windows")
    parser.add_argument("command", choices=["run", "init", "configure", "status", "admin-secret"],
                        nargs="?", default="run")
    parser.add_argument("--no-browser", action="store_true", help="не открывать браузер")
    args = parser.parse_args()
    try:
        root = os.environ.get("LOCALAPPDATA")
        if not root:
            raise SetupError("Windows не указала папку LOCALAPPDATA.")
        data = Path(root) / "tgtree"
        path = data / "tree.sqlite3"
        if args.command == "status" and not path.exists():
            print("Ёлка ещё не настроена. Запустите tgtree run.")
            return 0
        data.mkdir(parents=True, exist_ok=True)
        engine = connect_sqlite(path)
        try:
            if args.command == "status":
                run_configuration(engine, "status")
                return 0
            with exclusive_run(data):
                prepare_database(engine)
                current = current_configuration(engine)
                cipher = load_cipher(data, configured=current is not None)
                if args.command == "run":
                    run_tree(engine, data, cipher, not args.no_browser)
                elif args.command == "admin-secret":
                    run_configuration(engine, args.command)
                else:
                    if (args.command == "init") == (current is None):
                        default_port = (urlsplit(current.public_url).port or 80) if current else DEFAULT_PORT
                        run_configuration(engine, args.command, network_url(default_port), cipher=cipher, ask_token=True)
                    else:
                        run_configuration(engine, args.command)
        finally:
            engine.dispose()
    except KeyboardInterrupt:
        return 0
    except (EOFError, GetPassWarning):
        print("Для настройки откройте приложение в интерактивном терминале.", file=sys.stderr)
        return 1
    except (SetupError, OnboardingError, InvalidAdminSecret, TelegramError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    except (SQLAlchemyError, InvalidToken):
        print("Не удалось прочитать данные ёлки. Проверьте папку LOCALAPPDATA/tgtree.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
