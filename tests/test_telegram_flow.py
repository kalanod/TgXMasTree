"""Use a disposable Compose project with tests/test_onboarding.py applied to app.

Run this file inside bot. The Telegram HTTP server is a local fixture.
"""

import asyncio
import json
from contextlib import suppress
from unittest import IsolatedAsyncioTestCase, main

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiohttp import ClientSession, web

from bot.services.application import ApplicationUnavailable, TreeApplication
from bot.services.admin import SECRET_PROMPT
from bot.services.compliments import WEIGHTED_COMPLIMENTS
from bot.services.polling import poll
from bot.utils.Settings import load_internal_token


ORIGIN = "http://app:8000"
BOT = {
    "id": 12345, "is_bot": True, "first_name": "Test", "username": "test_tree_bot",
    "can_join_groups": True, "can_read_all_group_messages": False, "supports_inline_queries": False,
    "supports_guest_queries": False, "needs_inline_query_location": False,
    "can_connect_to_business": False, "has_main_web_app": False, "has_topics_enabled": False,
    "allows_users_to_create_topics": False, "has_topic_sidebar": False, "can_manage_bots": False,
    "supports_join_request_queries": False,
}


def person(owner):
    return {"id": owner, "is_bot": False, "first_name": f"User {owner}"}


def message(event, owner, **payload):
    return {
        "update_id": event,
        "message": {
            "message_id": event, "date": 1764800000, "from": person(owner),
            "chat": {"id": owner, "type": "private", "first_name": "User"}, **payload,
        },
    }


def clip(event, owner, filename="good", size=30000):
    return message(event, owner, video_note={
        "file_id": filename, "file_unique_id": filename, "length": 240, "duration": 3, "file_size": size,
    })


def button(event, owner, data):
    return {
        "update_id": event,
        "callback_query": {
            "id": f"opaque/id+{event}", "from": person(owner), "chat_instance": "chat",
            "message": message(event, owner, text="Бот")["message"], "data": data,
        },
    }


def button_data(markup, label):
    return next(
        button["callback_data"]
        for row in markup["inline_keyboard"]
        for button in row
        if button["text"] == label
    )


class RetryTree(TreeApplication):
    stalled = False

    async def upload(self, owner, key, data):
        if self.stalled:
            raise ApplicationUnavailable("test outage")
        return await super().upload(owner, key, data)


class TelegramFixture:
    def __init__(self, video):
        self.video = video
        self.queue = []
        self.replies = []
        self.acknowledged = set()
        self.downloads = []
        self.deleted = set()
        self.callback_answers = {}
        self.fail_poll = False
        self.poll_failed = asyncio.Event()
        self.ready = asyncio.Event()

    async def api(self, request):
        method = request.match_info["method"]
        form = await request.post()
        if method == "getMe":
            result = BOT
        elif method == "getUpdates":
            self.ready.set()
            if self.fail_poll:
                self.fail_poll = False
                self.poll_failed.set()
                return web.json_response({"ok": False, "error_code": 502, "description": "temporary"}, status=502)
            offset = int(form.get("offset", 0))
            self.acknowledged.update(item["update_id"] for item in self.queue if item["update_id"] < offset)
            self.queue = [item for item in self.queue if item["update_id"] >= offset]
            if not self.queue:
                await asyncio.sleep(.08)
            result = self.queue[:100]
        elif method == "getFile":
            result = {"file_id": form["file_id"], "file_unique_id": form["file_id"], "file_path": form["file_id"]}
        elif method in ("sendMessage", "editMessageText"):
            markup = form.get("reply_markup")
            self.replies.append((int(form["chat_id"]), form["text"], json.loads(markup) if markup else None))
            result = message(999, int(form["chat_id"]), text=form["text"])["message"]
        elif method == "answerCallbackQuery":
            self.callback_answers[form["callback_query_id"]] = form.get("text")
            result = True
        elif method == "deleteMessage":
            self.deleted.add(int(form["message_id"]))
            result = True
        else:
            raise AssertionError(method)
        return web.json_response({"ok": True, "result": result})

    async def download(self, request):
        name = request.match_info["name"]
        self.downloads.append(name)
        return web.Response(body=self.video if name == "good" else b"broken")

    async def wait_for(self, condition):
        async with asyncio.timeout(15):
            while not condition():
                await asyncio.sleep(.05)

    async def expect_reply(self, owner, text, *, after=0):
        def find():
            return next((
                item for item in self.replies[after:] if item[0] == owner and text in item[1]
            ), None)

        await self.wait_for(find)
        return find()[2]


class TelegramFlowTest(IsolatedAsyncioTestCase):
    async def test_polling_with_two_users_and_two_screens(self):
        async with ClientSession() as http:
            async with http.get(ORIGIN + "/static/scene/assets/cat.mp4") as response:
                response.raise_for_status()
                telegram = TelegramFixture(await response.read())
            app = web.Application()
            app.router.add_post("/bot{token}/{method}", telegram.api)
            app.router.add_get("/file/bot{token}/{name}", telegram.download)
            runner = web.AppRunner(app)
            await runner.setup()
            self.addAsyncCleanup(runner.cleanup)
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            port = runner.addresses[0][1]

            def make_bot(token):
                server = TelegramAPIServer.from_base(f"http://127.0.0.1:{port}")
                return Bot(token, session=AiohttpSession(api=server))

            tree = RetryTree(http, load_internal_token(), ORIGIN)
            worker = asyncio.create_task(poll(tree, make_bot))
            try:
                await asyncio.wait_for(telegram.ready.wait(), 10)
                await self.scenario(http, telegram, tree)
                await self.admin_scenario(http, telegram)
                await self.moderation_scenario(http, telegram)
            finally:
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker

            # Telegram may deliver an already processed event after the worker restarts.
            previous_size = len(telegram.replies)
            download_count = len(telegram.downloads)
            telegram.queue.append(clip(4, 101))
            restarted = asyncio.create_task(poll(tree, make_bot))
            try:
                await telegram.expect_reply(101, "Шарик на ёлке", after=previous_size)
                telegram.queue.append(message(111, 101, text="/admin"))
                menu = await telegram.expect_reply(101, "Фон · Современная квартира", after=previous_size)
                telegram.queue.append(button(112, 101, button_data(menu, "Советская квартира")))
                await telegram.expect_reply(101, "Фон · Советская квартира", after=previous_size)
                await telegram.wait_for(lambda: 112 in telegram.acknowledged)
                self.assertEqual(len(telegram.downloads), download_count)
                async with http.ws_connect(ORIGIN + "/ws/tree") as screen:
                    self.assertEqual((await screen.receive_json(timeout=4))["ornaments"], [])
            finally:
                restarted.cancel()
                with suppress(asyncio.CancelledError):
                    await restarted

    async def scenario(self, http, telegram, tree):
        async with (
            http.ws_connect(ORIGIN + "/ws/tree") as first,
            http.ws_connect(ORIGIN + "/ws/tree") as second,
        ):
            async def expect_screens(count):
                snapshot = await first.receive_json(timeout=12)
                self.assertEqual(await second.receive_json(timeout=12), snapshot)
                self.assertEqual(len(snapshot["ornaments"]), count)
                return snapshot

            self.assertEqual((await expect_screens(0))["revision"], 0)
            telegram.fail_poll = True
            await asyncio.wait_for(telegram.poll_failed.wait(), 5)
            telegram.queue.extend((message(1, 101, text="/start"), message(2, 102, text="hello")))
            await telegram.expect_reply(101, "https://tree.example/")
            await telegram.expect_reply(102, "Пришлите видеосообщение-кружок")

            tree.stalled = True
            telegram.queue.append(clip(3, 101))
            await telegram.expect_reply(101, "Я повторю попытку")
            self.assertNotIn(3, telegram.acknowledged)
            tree.stalled = False
            old = (await expect_screens(1))["ornaments"][0]
            first_button = await telegram.expect_reply(101, "Шарик на ёлке")
            text = next(text for owner, text, markup in telegram.replies if owner == 101 and markup == first_button)
            self.assertIn(text.split("\n\n", 1)[0], {phrase for _, phrase in WEIGHTED_COMPLIMENTS})
            self.assertEqual(first_button["inline_keyboard"][0][0]["text"], "Снять шарик")
            old_button = first_button["inline_keyboard"][0][0]["callback_data"]

            before = len(telegram.replies)
            telegram.queue.append(clip(4, 101))
            new = (await expect_screens(1))["ornaments"][0]
            self.assertEqual(old["slot_id"], new["slot_id"])
            self.assertNotEqual(old["video_url"], new["video_url"])
            refreshed = await telegram.expect_reply(101, "Шарик на ёлке", after=before)
            new_button = refreshed["inline_keyboard"][0][0]["callback_data"]
            telegram.queue.extend((button(5, 101, old_button), button(6, 102, new_button)))
            await telegram.expect_reply(101, "уже заменён")
            await telegram.expect_reply(102, "уже заменён")

            before = len(telegram.replies)
            telegram.queue.append(clip(7, 102))
            await expect_screens(2)
            second_markup = await telegram.expect_reply(102, "Шарик на ёлке", after=before)
            own_button = second_markup["inline_keyboard"][0][0]["callback_data"]
            telegram.queue.append(button(8, 102, own_button))
            await expect_screens(1)
            await telegram.expect_reply(102, "Шарик снят")
            telegram.queue.append(button(9, 101, new_button))
            await expect_screens(0)
            await telegram.expect_reply(101, "Шарик снят")
            telegram.queue.extend((clip(10, 102, "bad"), clip(11, 102, size=20_000_001)))
            await telegram.expect_reply(102, "Не получилось прочитать")
            await telegram.expect_reply(102, "слишком большой")
            await telegram.wait_for(lambda: 11 in telegram.acknowledged)

    async def admin_scenario(self, http, telegram):
        async with http.ws_connect(ORIGIN + "/ws/tree") as screen:
            baseline = await screen.receive_json(timeout=4)
            prompt = message(999, 101, text=SECRET_PROMPT)["message"]
            prompt["from"] = BOT
            telegram.queue.append(message(100, 101, text="/admin"))
            self.assertTrue((await telegram.expect_reply(101, SECRET_PROMPT))["force_reply"])
            telegram.queue.append(message(101, 101, text="wrong", reply_to_message=prompt))
            await telegram.expect_reply(101, "Секретное слово не совпало")
            telegram.queue.append(message(102, 101, text="admin", reply_to_message=prompt))
            menu = await telegram.expect_reply(101, "Лимит шариков · 24")
            self.assertTrue({101, 102} <= telegram.deleted)

            capacity_button = menu["inline_keyboard"][0][0]["callback_data"]
            telegram.queue.extend((button(103, 102, capacity_button), button(104, 101, capacity_button)))
            changed = await screen.receive_json(timeout=4)
            self.assertEqual(changed["capacity"], 23)
            self.assertEqual(changed["revision"], baseline["revision"] + 1)
            await telegram.wait_for(lambda: "opaque/id+104" in telegram.callback_answers)
            self.assertIn("Доступно администраторам", telegram.callback_answers["opaque/id+103"])

            menu = await telegram.expect_reply(101, "Лимит шариков · 23")
            wind_button = menu["inline_keyboard"][1][1]["callback_data"]
            telegram.queue.append(button(105, 101, wind_button))
            wind = await screen.receive_json(timeout=4)
            self.assertEqual(wind["snow_wind"]["wind_strength"], 125)
            menu = await telegram.expect_reply(101, "Сила ветра · 125%")
            telegram.queue.extend((button(106, 101, menu["inline_keyboard"][1][0]["callback_data"]),
                                   button(107, 101, menu["inline_keyboard"][0][1]["callback_data"])))
            while True:
                restored = await screen.receive_json(timeout=4)
                if restored["capacity"] == 24:
                    break
            self.assertEqual(restored["snow_wind"], baseline["snow_wind"])
            self.assertEqual(restored["room"], "soviet")
            room_button = button_data(menu, "Современная квартира")
            telegram.queue.append(button(108, 101, room_button))
            modern = await screen.receive_json(timeout=4)
            self.assertEqual(modern["room"], "modern")
            self.assertEqual(modern["snow_wind"], baseline["snow_wind"])
            self.assertEqual(modern["revision"], restored["revision"] + 1)
            await telegram.wait_for(lambda: 108 in telegram.acknowledged)

    async def moderation_scenario(self, http, telegram):
        async with http.ws_connect(ORIGIN + "/ws/tree") as screen:
            baseline = await screen.receive_json(timeout=4)
            self.assertFalse(baseline["show_ornament_numbers"])
            telegram.queue.append(message(200, 101, text="/admin"))
            settings = await telegram.expect_reply(101, "Настройки ёлки")
            open_menu = button_data(settings, "Снять шарики")
            telegram.queue.append(button(201, 102, open_menu))
            await telegram.wait_for(lambda: "opaque/id+201" in telegram.callback_answers)
            self.assertIn("Доступно администраторам", telegram.callback_answers["opaque/id+201"])

            telegram.queue.append(clip(202, 102))
            first = await screen.receive_json(timeout=12)
            self.assertFalse(first["show_ornament_numbers"])
            number = first["ornaments"][0]["slot_id"]
            telegram.queue.append(button(203, 101, open_menu))
            active = await screen.receive_json(timeout=4)
            self.assertTrue(active["show_ornament_numbers"])
            self.assertEqual(active["revision"], first["revision"])
            menu = await telegram.expect_reply(101, "Нажмите номер шарика")
            old_button = button_data(menu, f"№ {number}")

            telegram.queue.append(clip(204, 102))
            replaced = await screen.receive_json(timeout=12)
            self.assertEqual(replaced["ornaments"][0]["slot_id"], number)
            self.assertNotEqual(replaced["ornaments"], first["ornaments"])
            before = len(telegram.replies)
            telegram.queue.append(button(205, 101, old_button))
            refreshed = await telegram.expect_reply(101, "Нажмите номер шарика", after=before)
            self.assertIn("уже заменён", telegram.callback_answers["opaque/id+205"])
            current_button = button_data(refreshed, f"№ {number}")
            self.assertNotEqual(current_button, old_button)

            telegram.queue.append(button(206, 101, current_button))
            removed = await screen.receive_json(timeout=4)
            self.assertEqual(removed["ornaments"], [])
            self.assertTrue(removed["show_ornament_numbers"])
            empty = await telegram.expect_reply(101, "На ёлке пока нет шариков")
            self.assertIn(f"Шарик № {number} снят", telegram.callback_answers["opaque/id+206"])

            telegram.queue.append(button(207, 101, button_data(empty, "Готово")))
            closed = await screen.receive_json(timeout=4)
            self.assertFalse(closed["show_ornament_numbers"])
            await telegram.wait_for(lambda: 207 in telegram.acknowledged)


if __name__ == "__main__":
    main()
