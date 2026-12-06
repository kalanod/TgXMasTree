# /// script
# requires-python = ">=3.11"
# dependencies = ["psutil>=6,<8", "questionary>=2,<3"]
# ///

import argparse
import subprocess
import sys
from pathlib import Path

from src.common.host_network import SetupError, choose_port, lan_addresses, select_address


ROOT = Path(__file__).resolve().parent
OVERRIDE = ROOT / "compose.override.yaml"
GENERATED = "# Настройки порта, созданные tgtree.py"
BIND_ERRORS = (
    "address already in use", "port is already allocated", "ports are not available", "failed to bind host port",
)


def compose(*args: str, **options) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, **options)


def check_override() -> None:
    if OVERRIDE.exists() and not OVERRIDE.read_text(encoding="utf-8").startswith(GENERATED + "\n"):
        raise SetupError(f"Файл {OVERRIDE.name} уже задан вручную. Для такой установки используйте CLI в контейнере.")


def save_port(port: int) -> None:
    check_override()
    OVERRIDE.write_text(
        f'{GENERATED}\nservices:\n  app:\n    ports: !override\n      - "0.0.0.0:{port}:8000"\n',
        encoding="utf-8",
    )


def initialize() -> None:
    check_override()
    address = select_address(lan_addresses())
    port = choose_port()
    url = f"http://{address}:{port}/"

    compose("up", "--wait", "--wait-timeout", "120", "db", "seaweedfs", check=True)
    compose("run", "--rm", "--no-deps", "-T", "provision", check=True)
    compose("run", "--rm", "--no-deps", "app", "tgtree", "init", "--public-url", url, check=True)
    while True:
        save_port(port)
        print(f"Запускаю ёлку на порту {port}…", flush=True)
        result = compose("up", "--wait", "--wait-timeout", "120", stderr=subprocess.PIPE, text=True, errors="replace")
        if result.returncode == 0:
            print(f"Ёлка открыта по адресу {url}")
            return
        if not any(message in result.stderr.lower() for message in BIND_ERRORS):
            print(result.stderr, file=sys.stderr, end="")
            raise SetupError("Не удалось запустить Compose. После устранения ошибки повторите docker compose up --wait.")
        print(f"Порт {port} заняли во время запуска. Выберите другой.")
        port = choose_port()
        url = f"http://{address}:{port}/"
        compose("run", "--rm", "--no-deps", "-T", "app", "tgtree", "configure", "--public-url", url, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Первичная настройка Telegram Tree с хоста")
    parser.add_argument("command", choices=["init"])
    parser.parse_args()
    try:
        initialize()
    except (KeyboardInterrupt, EOFError):
        print("\nНастройка отменена.", file=sys.stderr)
        return 130
    except FileNotFoundError as error:
        print(f"Не найден файл или команда: {error.filename}", file=sys.stderr)
        return 1
    except (OSError, SetupError) as error:
        print(error, file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        return error.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
