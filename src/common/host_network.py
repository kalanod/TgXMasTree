import socket
from ipaddress import IPv4Address

import psutil
import questionary


DEFAULT_PORT = 8080


class SetupError(RuntimeError):
    pass


def lan_addresses() -> dict[IPv4Address, str]:
    addresses = {}
    stats = psutil.net_if_stats()
    for interface, entries in psutil.net_if_addrs().items():
        if interface not in stats or not stats[interface].isup:
            continue
        for entry in entries:
            if entry.family != socket.AF_INET:
                continue
            address = IPv4Address(entry.address)
            if not (address.is_loopback or address.is_link_local or address.is_unspecified):
                addresses.setdefault(address, interface)
    return addresses


def select_address(addresses: dict[IPv4Address, str]) -> IPv4Address:
    if not addresses:
        raise SetupError("Не нашёл IPv4 в локальной сети. Подключите Wi-Fi или кабель и повторите настройку.")
    if len(addresses) == 1:
        return next(iter(addresses))
    return questionary.select(
        "Выберите сетевой интерфейс стрелками и нажмите Enter",
        choices=[questionary.Choice(f"{name} · {ip}", value=ip) for ip, name in addresses.items()],
    ).unsafe_ask()


def listen_port(port: int) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("0.0.0.0", port))
        listener.listen()
    except BaseException:
        listener.close()
        raise
    return listener


def port_available(port: int) -> bool:
    try:
        with listen_port(port):
            return True
    except OSError:
        return False


def choose_port(default: int = DEFAULT_PORT) -> int:
    while True:
        text = input(f"Порт веб-экрана [{default}]: ").strip() or str(default)
        if not text.isascii() or not text.isdecimal() or len(text) > 5 or not 1 <= int(text) <= 65535:
            print("Введите целое число от 1 до 65535.")
            continue
        port = int(text)
        if port_available(port):
            return port
        print(f"Порт {port} занят или недоступен. Выберите другой.")
