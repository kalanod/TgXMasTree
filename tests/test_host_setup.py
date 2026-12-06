import socket
from ipaddress import IPv4Address
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

import tgtree
from src.common.host_network import port_available


class HostSetupTest(TestCase):
    def test_select_connected_interface_with_arrow(self):
        interface_addresses = {
            "Loopback": ["127.0.0.1"],
            "Offline": ["192.168.10.11"],
            "Wi-Fi": ["169.254.1.1", "192.168.10.12"],
            "Ethernet": ["192.168.10.13"],
        }
        with (
            patch("src.common.host_network.psutil.net_if_addrs", return_value={
                name: [SimpleNamespace(family=socket.AF_INET, address=ip) for ip in values]
                for name, values in interface_addresses.items()
            }),
            patch("src.common.host_network.psutil.net_if_stats", return_value={
                name: SimpleNamespace(isup=name != "Offline") for name in interface_addresses
            }),
        ):
            addresses = tgtree.lan_addresses()
        self.assertEqual(list(addresses.values()), ["Wi-Fi", "Ethernet"])
        with create_pipe_input() as keys, create_app_session(input=keys, output=DummyOutput()):
            keys.send_text("\x1b[B\r")
            self.assertEqual(tgtree.select_address(addresses), IPv4Address("192.168.10.13"))

    def test_busy_port_repeats_prompt_and_enter_uses_default(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            busy = listener.getsockname()[1]
            self.assertFalse(port_available(busy))
        with (
            patch("builtins.input", side_effect=["65536", "8090", ""]),
            patch("src.common.host_network.port_available", side_effect=[False, True]),
            patch("builtins.print") as print_message,
        ):
            self.assertEqual(tgtree.choose_port(), 8080)
            print_message.assert_any_call("Порт 8090 занят или недоступен. Выберите другой.")

    def test_bind_race_sets_same_port_in_compose_and_bot(self):
        with TemporaryDirectory() as directory:
            override = Path(directory) / "compose.override.yaml"
            with (
                patch("tgtree.OVERRIDE", override),
                patch("tgtree.lan_addresses", return_value={IPv4Address("192.168.1.9"): "LAN"}),
                patch("tgtree.choose_port", side_effect=[8080, 8090]),
                patch("tgtree.compose", side_effect=[
                    CompletedProcess([], 0),
                    CompletedProcess([], 0),
                    CompletedProcess([], 0),
                    CompletedProcess([], 1, stderr="port is already allocated\n"),
                    CompletedProcess([], 0),
                    CompletedProcess([], 0),
                ]) as compose,
                patch("builtins.print"),
            ):
                tgtree.initialize()
            self.assertIn('"0.0.0.0:8090:8000"', override.read_text(encoding="utf-8"))
            self.assertIn("http://192.168.1.9:8080/", compose.call_args_list[2].args)
            self.assertIn("http://192.168.1.9:8090/", compose.call_args_list[4].args)


if __name__ == "__main__":
    main()
