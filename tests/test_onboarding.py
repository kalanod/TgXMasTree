"""Use a fresh, disposable Compose project. Run with docker compose exec -T app python -."""

import io
import json
from contextlib import redirect_stderr, redirect_stdout
from unittest import TestCase, main
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.cli import main as cli
from app.db.connection import connect_database
from app.services.onboarding import OnboardingError, current_configuration, save_configuration, validate_public_url
from app.utils.Settings import (
    APP_PASSWORD_FILE,
    APP_ROLE,
    INTERNAL_TOKEN_FILE,
    database_url,
    load_secret,
)


TOKEN = "12345:mock-telegram-token"
NEW_TOKEN = "12345:mock-rotated-token"
BOT = {"id": 12345, "username": "test_tree_bot"}
BASE_URL = "http://127.0.0.1:8000"
LAN_URL = "http://192.168.1.10:8080/"


def telegram_reply(result: dict) -> io.BytesIO:
    return io.BytesIO(json.dumps({"ok": True, "result": result}).encode())


class OnboardingTest(TestCase):
    def run_cli(self, command, *, token=None, url="", replies=(), arguments=(), secret=""):
        output = io.StringIO()
        errors = io.StringIO()
        address = {"side_effect": url} if isinstance(url, Exception) else {"return_value": url}
        with (
            patch("app.cli._read_hidden", side_effect=[token, secret]) as token_input,
            patch("builtins.input", **address) as address_input,
            patch("common.telegram.urlopen", side_effect=replies) as telegram,
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            result = cli([command, *arguments])
            if arguments:
                address_input.assert_not_called()
                if command == "configure":
                    token_input.assert_not_called()
        messages = output.getvalue() + errors.getvalue()
        self.assertNotIn(TOKEN, messages)
        self.assertNotIn(NEW_TOKEN, messages)
        return result, messages, telegram.call_count

    def test_onboarding_through_cli_and_http(self):
        engine = connect_database(database_url(APP_ROLE, APP_PASSWORD_FILE))
        self.addCleanup(engine.dispose)
        self.assertIsNone(current_configuration(engine), "Run against a fresh disposable project")
        with urlopen(BASE_URL, timeout=5) as screen:
            self.assertIn("Бот ещё не настроен", screen.read().decode())
        with self.assertRaises(HTTPError) as qr_missing:
            urlopen(f"{BASE_URL}/scene/telegram-qr.svg", timeout=5)
        self.assertEqual(qr_missing.exception.code, 404)
        qr_missing.exception.close()
        self.assertIn("ещё не настроен", self.run_cli("status")[1])
        self.assertEqual(self.run_cli("init", token="")[0], 1)

        rejected = HTTPError("https://api.telegram.org/", 401, "Unauthorized", {}, io.BytesIO())
        self.assertIn("отклонил токен", self.run_cli("init", token=TOKEN, replies=[rejected])[1])
        outage = URLError("unavailable")
        self.assertIn("недоступен", self.run_cli("init", token=TOKEN, replies=[outage])[1])
        replies = [telegram_reply(BOT), telegram_reply({"url": "https://previous.example/webhook"})]
        self.assertIn("настроен webhook", self.run_cli("init", token=TOKEN, replies=replies)[1])

        replies = [telegram_reply(BOT), telegram_reply({"url": ""})]
        self.assertEqual(self.run_cli("init", token=TOKEN, url=EOFError(), replies=replies)[0], 130)
        self.assertIsNone(current_configuration(engine))

        replies = [telegram_reply(BOT), telegram_reply({"url": ""})]
        status, output, calls = self.run_cli(
            "init", token=TOKEN, arguments=("--public-url", LAN_URL), replies=replies,
        )
        self.assertEqual(status, 0)
        self.assertIn("https://t.me/test_tree_bot", output)
        self.assertEqual(calls, 2)
        self.assertEqual(self.run_cli("init")[0], 1)

        config = current_configuration(engine)
        self.assertNotIn(TOKEN.encode(), config.encrypted_token)
        with urlopen(BASE_URL, timeout=5) as screen:
            html = screen.read().decode()
            self.assertIn("https://t.me/test_tree_bot", html)
            self.assertNotIn(TOKEN, html)
            self.assertNotIn("data-slot-id", html)
        with urlopen(f"{BASE_URL}/scene/telegram-qr.svg", timeout=5) as qr:
            self.assertEqual(qr.headers.get_content_type(), "image/svg+xml")
            self.assertIn(b"<svg", qr.read())
        with urlopen(f"{BASE_URL}/?preview=1", timeout=5) as screen:
            html = screen.read().decode()
            self.assertEqual(html.count("data-slot-id="), 9)
            self.assertEqual(html.count("<video "), 3)

        endpoint = BASE_URL + "/internal/bot/configuration"
        with self.assertRaises(HTTPError) as unauthorized:
            urlopen(endpoint, timeout=5)
        self.assertEqual(unauthorized.exception.code, 401)
        unauthorized.exception.close()
        authorization = {"Authorization": f"Bearer {load_secret(INTERNAL_TOKEN_FILE)}"}
        with urlopen(Request(endpoint, headers=authorization), timeout=5) as response:
            self.assertEqual(json.load(response), {
                "revision": 1, "telegram_id": 12345, "token": TOKEN, "public_url": LAN_URL,
            })
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        with urlopen(Request(f"{endpoint}?after_revision=1", headers=authorization), timeout=5) as unchanged:
            self.assertEqual(unchanged.status, 204)

        self.assertEqual(self.run_cli("configure", token="", url="ftp://test.example")[0], 1)
        self.assertEqual(self.run_cli("configure", token=NEW_TOKEN, replies=[outage])[0], 1)
        self.assertEqual(current_configuration(engine).revision, 1)
        self.assertEqual(self.run_cli("configure", arguments=("--public-url", "https://tree.example/"))[::2], (0, 0))
        self.assertEqual(current_configuration(engine).encrypted_token, config.encrypted_token)
        with self.assertRaises(OnboardingError):
            save_configuration(engine, config, "https://stale.example/", None)
        self.assertIn("https://tree.example/", self.run_cli("status")[1])

        replies = [telegram_reply(BOT), telegram_reply({"url": ""})]
        self.assertEqual(self.run_cli("configure", token=NEW_TOKEN, replies=replies)[0], 0)
        with urlopen(Request(f"{endpoint}?after_revision=2", headers=authorization), timeout=5) as changed:
            self.assertEqual(json.load(changed), {
                "revision": 3, "telegram_id": 12345, "token": NEW_TOKEN, "public_url": "https://tree.example/",
            })

    def test_require_address_reachable_from_another_device(self):
        for value in ("", "http://localhost:8080", "http://127.1.2.3", "http://[::1]", "http://[::ffff:127.0.0.1]", "http://0.0.0.0"):
            with self.subTest(value=value), self.assertRaises(OnboardingError):
                validate_public_url(value)
        self.assertEqual(validate_public_url(LAN_URL), LAN_URL)


if __name__ == "__main__":
    main()
