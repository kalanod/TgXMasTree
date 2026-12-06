"""Use a fresh disposable Compose project: docker compose exec -T app python - < tests/test_tree.py"""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from unittest import TestCase, main
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

from botocore.exceptions import ClientError
from sqlalchemy import insert
from websockets.sync.client import connect

from app.db.connection import connect_database
from app.db.models import TreeOrnament
from app.db.repository import read_s3_credentials
from app.services.scene import ASSET_ROOT, SLOT_ORDER, load_slots
from app.services.storage import S3MediaStorage, storage_from_encrypted
from app.services.tree import TreeService, media_key
from app.utils.Settings import APP_PASSWORD_FILE, APP_ROLE, INTERNAL_TOKEN_FILE, S3_BUCKET, database_url, load_secret


BASE = "http://127.0.0.1:8000"
WS = "ws://127.0.0.1:8000/ws/tree"
ASSETS = ASSET_ROOT / "static/scene/assets"


def request(method, path, *, payload=None, headers=None):
    try:
        response = urlopen(Request(BASE + path, method=method, data=payload, headers=headers or {}), timeout=80)
    except HTTPError as error:
        response = error
    with closing(response):
        return response.code, response.headers, response.read()


class TreeTest(TestCase):
    def setUp(self):
        self.authorization = {"Authorization": f"Bearer {load_secret(INTERNAL_TOKEN_FILE)}"}
        self.video = (ASSETS / "cat.mp4").read_bytes()
        self.other_video = (ASSETS / "portrait.mp4").read_bytes()
        self.engine = connect_database(database_url(APP_ROLE, APP_PASSWORD_FILE))
        self.addCleanup(self.engine.dispose)

    def command(self, method, owner, key, *, suffix="", payload=None):
        headers = {**self.authorization, "Idempotency-Key": key, "Content-Type": "video/mp4"}
        status, _, body = request(method, f"/internal/tree/ornaments/{owner}{suffix}", payload=payload, headers=headers)
        return status, json.loads(body)

    def test_tree_workflow(self):
        self.assertEqual(request("PUT", "/internal/tree/ornaments/101", payload=self.video)[0], 401)
        with connect(WS) as screen1, connect(WS) as screen2:
            initial = json.loads(screen1.recv(timeout=5))
            self.assertEqual(initial["ornaments"], [])
            self.assertEqual(initial["capacity"], 24)
            self.assertEqual(json.loads(screen2.recv(timeout=5)), initial)

            status, new = self.command("PUT", 101, "message:101:1", payload=self.video)
            self.assertEqual(status, 200)
            self.assertEqual(new["slot_id"], SLOT_ORDER[0])
            first = json.loads(screen1.recv(timeout=5))
            self.assertEqual(json.loads(screen2.recv(timeout=5)), first)
            self.assertEqual(first["revision"], new["revision"])
            self.assertEqual(first["ornaments"][0]["slot_id"], new["slot_id"])
            self.assertNotIn("owner_id", json.dumps(first))
            first_url = first["ornaments"][0]["video_url"]
            self.assertTrue(first_url.endswith("/boomerang.mp4"))
            poster = first["ornaments"][0]["poster_url"]
            self.assertEqual(self.command("PUT", 101, "message:101:1"), (200, new))
            self.assertEqual(self.command("PUT", 102, "message:101:1", payload=self.video)[0], 409)

            status, headers, full = request("GET", first_url)
            self.assertEqual(status, 200)
            self.assertEqual(headers["Cache-Control"], "private, max-age=300, immutable")
            self.assertEqual(int(headers["Content-Length"]), len(full))
            self.assertEqual(request("GET", poster)[2][:3], b"\xff\xd8\xff")
            self.assertEqual(request("HEAD", first_url)[1]["Content-Length"], str(len(full)))
            status, partial_headers, partial = request("GET", first_url, headers={"Range": "bytes=8-47"})
            self.assertEqual((status, partial), (206, full[8:48]))
            self.assertEqual(partial_headers["Content-Range"], f"bytes 8-47/{len(full)}")
            self.assertEqual(request("GET", first_url, headers={"Range": "bytes=-12"})[2], full[-12:])
            status, rejected_range, _ = request("GET", first_url, headers={"Range": f"bytes={len(full)}-"})
            self.assertEqual((status, rejected_range["Content-Range"]), (416, f"bytes */{len(full)}"))
            self.assertEqual(request("GET", first_url, headers={"If-None-Match": "W/" + headers["ETag"]})[0], 304)
            self.assertEqual(request("GET", first_url, headers={"Range": "bytes=0-5", "If-Range": '"old"'})[2], full)

            size_limit = TreeService(self.engine, None).upload_limit()
            oversized_headers = {
                **self.authorization, "Content-Type": "video/mp4", "Idempotency-Key": "over-limit",
                "Content-Length": str(size_limit + 1),
            }
            self.assertEqual(request("PUT", "/internal/tree/ornaments/101", headers=oversized_headers)[0], 413)
            self.assertEqual(self.command("PUT", 101, "message:101:invalid", payload=b"not video")[0], 422)
            self.assertEqual(request("GET", first_url)[2], full)

            screen2.close()
            status, replacement = self.command("PUT", 101, "message:101:2", payload=self.other_video)
            self.assertEqual((status, replacement["slot_id"]), (200, new["slot_id"]))
            self.assertNotEqual(replacement["media_id"], new["media_id"])
            second = json.loads(screen1.recv(timeout=5))
            second_url = second["ornaments"][0]["video_url"]
            self.assertEqual(request("GET", first_url, headers={"If-None-Match": headers["ETag"]})[0], 404)
            with connect(WS) as reconnected:
                self.assertEqual(json.loads(reconnected.recv(timeout=5)), second)

            suffix = "/" + replacement["media_id"]
            self.assertEqual(self.command("DELETE", 102, "callback:wrong-owner", suffix=suffix)[0], 409)
            self.assertEqual(self.command("DELETE", 101, "callback:old", suffix="/" + new["media_id"])[0], 409)
            status, removed = self.command("DELETE", 101, "callback:current", suffix=suffix)
            self.assertEqual(status, 200)
            self.assertEqual(self.command("DELETE", 101, "callback:current", suffix=suffix), (200, removed))
            self.assertEqual(json.loads(screen1.recv(timeout=5))["ornaments"], [])
            self.assertEqual(request("GET", second_url)[0], 404)

        with self.engine.connect() as connection:
            credentials = read_s3_credentials(connection)
        with closing(storage_from_encrypted(credentials)) as storage:
            tree = TreeService(self.engine, S3MediaStorage(storage))
            legacy = uuid4()
            storage.put_object(Bucket=S3_BUCKET, Key=media_key(legacy, "video.mp4"), Body=self.video)
            with self.engine.begin() as connection:
                connection.execute(insert(TreeOrnament).values(owner_id=103, slot_id=SLOT_ORDER[0], media_id=legacy))
            before = tree.snapshot()
            self.assertEqual(before["ornaments"][0]["video_url"], f"/media/{legacy}/video.mp4")
            self.assertTrue(tree.complete_boomerang(legacy))
            self.assertFalse(tree.complete_boomerang(legacy))
            after = tree.snapshot()
            self.assertEqual(after["revision"], before["revision"] + 1)
            self.assertEqual(after["ornaments"][0]["video_url"], f"/media/{legacy}/boomerang.mp4")
            self.assertEqual(after["ornaments"][0]["poster_url"], before["ornaments"][0]["poster_url"])
            self.assertEqual(request("GET", after["ornaments"][0]["video_url"])[0], 200)
            self.assertEqual(request("GET", before["ornaments"][0]["video_url"])[2], self.video)
            self.assertEqual(self.command("DELETE", 103, "callback:legacy", suffix=f"/{legacy}")[0], 200)

        with self.engine.begin() as connection:
            connection.execute(insert(TreeOrnament), [
                {"owner_id": 1000 + slot.id, "slot_id": slot.id, "media_id": uuid4()}
                for slot in load_slots()[:-1]
            ])
        with ThreadPoolExecutor(max_workers=2) as pool:
            race = [
                pool.submit(self.command, "PUT", owner, f"message:{owner}:1", payload=self.video)
                for owner in (201, 202)
            ]
        results = [future.result() for future in race]
        self.assertEqual(sorted(status for status, _ in results), [200, 409])
        winner = next(result for status, result in results if status == 200)
        self.assertEqual(winner["slot_id"], load_slots()[-1].id)
        full = next(result for status, result in results if status == 409)
        self.assertEqual((full["outcome"], full["capacity"]), ("tree_full", 24))

        with closing(storage_from_encrypted(credentials)) as storage:
            tree = TreeService(self.engine, S3MediaStorage(storage))
            retired_key = media_key(UUID(new["media_id"]), "video.mp4")
            current_key = media_key(UUID(winner["media_id"]), "boomerang.mp4")
            tree.cleanup()
            storage.head_object(Bucket=S3_BUCKET, Key=retired_key)
            with patch("app.services.tree.MEDIA_RETENTION", -timedelta(seconds=5)):
                tree.cleanup()
            with self.assertRaises(ClientError):
                storage.head_object(Bucket=S3_BUCKET, Key=retired_key)
            storage.head_object(Bucket=S3_BUCKET, Key=current_key)


if __name__ == "__main__":
    main()
