"""Use a disposable Compose project after test_onboarding and before test_tree."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
from io import StringIO
from unittest import TestCase, main
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from sqlalchemy import delete, func, insert, select, update
from websockets.sync.client import connect

from app.cli import main as cli
from app.db.connection import connect_database
from app.db.models import InstallationSettings, ModerationSession, TreeOrnament, TreeState
from app.services.scene import SLOT_ORDER
from app.services.tree import Command, TreeService
from app.utils.Settings import APP_PASSWORD_FILE, APP_ROLE, INTERNAL_TOKEN_FILE, database_url, load_secret


class AdminTest(TestCase):
    def setUp(self):
        self.headers = {
            "Authorization": f"Bearer {load_secret(INTERNAL_TOKEN_FILE)}",
            "Content-Type": "application/json",
        }
        self.engine = connect_database(database_url(APP_ROLE, APP_PASSWORD_FILE))
        self.addCleanup(self.engine.dispose)

    def request(self, method, owner, path="", payload=None, authenticated=True, key=None):
        data = None if payload is None else json.dumps(payload).encode()
        headers = self.headers.copy() if authenticated else {}
        if key is not None:
            headers["Idempotency-Key"] = key
        try:
            response = urlopen(Request(
                f"http://127.0.0.1:8000/internal/admin/{owner}{path}",
                data=data, method=method, headers=headers,
            ), timeout=10)
        except HTTPError as error:
            response = error
        with closing(response):
            return response.status, json.load(response)

    def claim(self, owner, secret):
        status, response = self.request("POST", owner, "/claim", {"secret": secret})
        self.assertEqual(status, 200)
        return response["status"]

    def change(self, owner, setting, expected, value):
        return self.request("PUT", owner, "/settings", {"setting": setting, "expected": expected, "value": value})

    def test_role_enrollment_and_settings(self):
        self.assertEqual(self.request("GET", 201, authenticated=False)[0], 401)
        self.assertEqual(self.request("POST", 201, "/claim", {"secret": {"value": "malformed-secret"}}),
                         (422, {"detail": "invalid_admin_secret"}))
        self.assertEqual(self.change(201, "capacity", 24, 6), (403, {"detail": "admin_required"}))
        self.assertEqual(self.change(201, "room", "soviet", "modern"), (403, {"detail": "admin_required"}))
        for _ in range(5):
            self.assertEqual(self.claim(201, "wrong secret"), "wrong_secret")
        self.assertEqual(self.claim(201, "admin"), "try_later")

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.claim(202, "admin"), range(2)))
        self.assertEqual(results, ["admin", "admin"])
        self.assertEqual(self.request("GET", 202)[1]["status"], "admin")
        self.assertEqual(self.request("GET", 202)[1]["settings"]["room"], "soviet")
        self.assertEqual(self.change(202, "room", "soviet", "unsupported")[0], 422)
        self.assertEqual(self.change(202, "room", "soviet", "modern")[1]["room"], "modern")
        self.assertEqual(self.change(202, "room", "soviet", "modern")[1]["room"], "modern")
        self.assertEqual(self.change(202, "room", "modern", "soviet")[1]["room"], "soviet")
        self.assertEqual(self.change(202, "capacity", 24, 5), (422, {"detail": "setting_out_of_range"}))
        self.assertEqual(self.change(202, "capacity", 24, "6")[0], 422)

        with self.engine.begin() as connection:
            connection.execute(insert(TreeOrnament), [
                {"owner_id": 300 + index, "slot_id": slot_id, "media_id": uuid4()}
                for index, slot_id in enumerate(SLOT_ORDER[:7])
            ])
        self.addCleanup(self.remove_test_ornaments)
        self.assertEqual(self.change(202, "capacity", 24, 6), (409, {"detail": "capacity_occupied"}))
        self.assertEqual(self.change(202, "capacity", 24, 7)[1]["capacity"], 7)
        self.assertEqual(self.change(202, "capacity", 24, 7)[1]["capacity"], 7)
        self.assertEqual(self.change(202, "capacity", 24, 8), (409, {"detail": "setting_changed"}))
        tree = TreeService(self.engine, None)
        blocked = tree._apply(Command("test:settings:full", "put", 399), uuid4())
        self.assertEqual((blocked.outcome, blocked.capacity), ("tree_full", 7))
        replaced = tree._apply(Command("test:settings:replace", "put", 300), uuid4())
        self.assertEqual((replaced.outcome, replaced.slot_id), ("applied", SLOT_ORDER[0]))
        self.assertEqual(self.change(202, "capacity", 7, 24)[1]["capacity"], 24)

        secret = "Зимний пароль"
        with patch("app.cli._read_hidden", return_value=secret), redirect_stdout(StringIO()) as output:
            self.assertEqual(cli(["admin-secret"]), 0)
        self.assertNotIn(secret, output.getvalue())
        with self.engine.connect() as connection:
            stored = connection.execute(select(InstallationSettings.admin_secret_hash)).scalar_one()
        self.assertNotIn(secret.encode(), stored)
        self.assertEqual(self.claim(203, "admin"), "wrong_secret")
        self.assertEqual(self.claim(203, secret), "admin")
        self.assertEqual(self.request("GET", 202)[1]["status"], "admin")
        self.check_moderation(tree, replaced.media_id)

    def check_moderation(self, tree, media_id):
        target = f"/moderation/{media_id}"
        self.assertEqual(self.request("DELETE", 201, target, key="test:unauthorized")[0], 403)
        self.assertEqual(self.request("PUT", 201, "/moderation", {"active": True})[0], 403)
        self.assertFalse(tree.snapshot()["show_ornament_numbers"])
        for owner in (202, 203):
            self.assertEqual(self.request("PUT", owner, "/moderation", {"active": True})[0], 200)
        self.assertEqual(self.request("PUT", 202, "/moderation", {"active": False})[0], 200)
        self.assertTrue(tree.snapshot()["show_ornament_numbers"])
        with self.engine.begin() as connection:
            connection.execute(update(ModerationSession).values(expires_at=func.now()))
        self.assertFalse(tree.snapshot()["show_ornament_numbers"])
        self.assertEqual(
            self.request("DELETE", 203, target, key="test:expired"), (409, {"detail": "moderation_expired"}),
        )
        self.assertEqual(self.request("PUT", 203, "/moderation", {"active": True})[0], 200)
        removed = self.request("DELETE", 203, target, key="test:remove")
        self.assertEqual((removed[0], removed[1]["outcome"]), (200, "applied"))
        self.assertEqual(self.request("PUT", 203, "/moderation", {"active": False})[0], 200)
        self.assertEqual(self.request("DELETE", 203, target, key="test:remove"), removed)
        self.assertFalse(tree.snapshot()["show_ornament_numbers"])

    def remove_test_ornaments(self):
        with self.engine.begin() as connection:
            connection.execute(delete(TreeOrnament).where(TreeOrnament.owner_id.between(300, 306)))
            revision = connection.execute(
                update(TreeState).values(revision=TreeState.revision + 1).returning(TreeState.revision)
            ).scalar_one()
        with connect("ws://127.0.0.1:8000/ws/tree") as screen:
            while json.loads(screen.recv(timeout=5))["revision"] < revision:
                pass


if __name__ == "__main__":
    main()
