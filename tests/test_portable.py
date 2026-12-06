import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from ipaddress import IPv4Address
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

from cryptography.fernet import Fernet

from app.db.connection import connect_sqlite
from app.db.portable import prepare_database
from app.services.admin import AdminService, hash_admin_secret
from app.services.media_storage import FileMediaStorage
from app.services.onboarding import configuration_token, current_configuration, save_configuration
from app.services.scene import ASSET_ROOT
from app.services.tree import Command, TreeService, media_key
from common.scene_settings import Setting, SettingChange
from common.telegram import BotIdentity


class PortableTest(TestCase):
    def setUp(self):
        work = TemporaryDirectory(prefix="tgtree test ")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.engine = connect_sqlite(self.root / "tree.sqlite3")
        self.addCleanup(self.engine.dispose)
        prepare_database(self.engine)
        self.storage = FileMediaStorage(self.root / "media")
        self.tree = TreeService(self.engine, self.storage)
        self.admin = AdminService(self.engine)
        self.cipher = Fernet(Fernet.generate_key())
        save_configuration(self.engine, None, "http://192.168.1.9:8080/", (BotIdentity(12345, "tree_bot"), "token"),
                           hash_admin_secret("secret"), self.cipher)

    def test_video_reopens_and_admin_removes_it(self):
        source = self.root / "input.mp4"
        copyfile(ASSET_ROOT / "static/scene/assets/cat.mp4", source)
        result = self.tree.upload(Command("message:1", "put", 1), source)
        self.assertEqual(result.outcome, "applied")
        self.assertEqual(self.admin.claim(2, "wrong secret").status, "wrong_secret")
        self.assertEqual(self.admin.claim(2, "secret").status, "admin")
        prepare_database(self.engine)
        self.assertEqual(configuration_token(current_configuration(self.engine), self.cipher), "token")
        self.assertEqual(self.admin.access(2).status, "admin")
        self.assertEqual(len(self.tree.snapshot()["ornaments"]), 1)

        key = media_key(UUID(result.media_id), "boomerang.mp4")
        source, size = self.storage.open(key, (0, 15))
        with closing(source) as stream:
            self.assertEqual(size, 16)
            self.assertIn(b"ftyp", stream.read(size))
        menu = self.admin.set_moderation(2, True)
        self.assertEqual(menu.ornaments[0].slot_id, result.slot_id)
        self.assertTrue(self.tree.snapshot()["show_ornament_numbers"])
        self.assertEqual(self.tree.moderate_ornament(2, "moderate:1", UUID(result.media_id)).outcome, "applied")
        self.admin.set_moderation(2, False)
        self.assertEqual(self.tree.snapshot()["ornaments"], [])
        self.assertFalse(self.tree.snapshot()["show_ornament_numbers"])

    def test_concurrent_uploads_respect_capacity(self):
        self.admin.claim(2, "secret")
        self.admin.change_setting(2, SettingChange(setting=Setting.CAPACITY, expected=24, value=6))

        def append(owner):
            return self.tree._apply(Command(f"message:{owner}", "put", owner), uuid4())

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(append, range(1, 9)))
        self.assertEqual(sum(result.outcome == "applied" for result in results), 6)
        self.assertEqual(sum(result.outcome == "tree_full" for result in results), 2)
        self.assertEqual(len({result.slot_id for result in results if result.slot_id is not None}), 6)


@skipUnless(sys.platform == "win32", "Windows portable launcher")
class WindowsLauncherTest(TestCase):
    def test_run_configures_a_fresh_profile_and_reopens_it(self):
        from portable.main import main
        from common.host_network import listen_port

        with listen_port(0) as listener:
            port = listener.getsockname()[1]
        with (
            TemporaryDirectory(prefix="tgtree test ") as directory,
            patch.dict("os.environ", {"LOCALAPPDATA": directory}),
            patch.object(sys, "argv", ["tgtree", "run", "--no-browser"]),
            patch("portable.main.lan_addresses", return_value={IPv4Address("192.168.1.9"): "LAN"}),
            patch("portable.main.choose_port", return_value=port) as choose_port,
            patch("app.cli._read_hidden", side_effect=["12345:fixture", ""]),
            patch("app.cli.validate_bot", return_value=BotIdentity(12345, "tree_bot")),
            patch("portable.main.serve", new_callable=AsyncMock) as serve,
        ):
            self.assertEqual(main(), 0)
            self.assertEqual(main(), 0)
            self.assertEqual(serve.await_count, 2)
            choose_port.assert_called_once()
