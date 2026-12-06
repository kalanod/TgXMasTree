"""Run against the provisioned stack: docker compose exec -T app python - < tests/test_installation.py"""

from contextlib import closing
from unittest import TestCase, main
from uuid import uuid4

import boto3
from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import ClientError
from sqlalchemy import select

from app.db.connection import connect_database
from app.db.models import InstallationSettings
from app.db.repository import read_s3_credentials
from app.services.storage import storage_from_encrypted
from app.utils.Settings import APP_PASSWORD_FILE, APP_ROLE, S3_BUCKET, S3_ENDPOINT, database_url


class InstallationTest(TestCase):
    def setUp(self) -> None:
        self.engine = connect_database(database_url(APP_ROLE, APP_PASSWORD_FILE))
        self.addCleanup(self.engine.dispose)

    def test_application_database_role_has_limited_access(self) -> None:
        with self.engine.connect() as connection:
            row = connection.execute(
                select(InstallationSettings.max_upload_bytes, InstallationSettings.max_parallel_videos)
            ).one()
            self.assertGreater(row.max_upload_bytes, 0)
            self.assertGreater(row.max_parallel_videos, 0)
            self.assertFalse(connection.exec_driver_sql(
                "SELECT has_schema_privilege(current_user, 'tgtree', 'CREATE')"
            ).scalar_one())
            self.assertFalse(connection.exec_driver_sql(
                "SELECT pg_has_role(current_user, 'tgtree_migration', 'MEMBER')"
            ).scalar_one())

    def test_storage_access_and_anonymous_denial(self) -> None:
        with self.engine.connect() as connection:
            credentials = read_s3_credentials(connection)
        key = f"installation-check/{uuid4()}"
        payload = b"tgtree-storage-check"
        unsigned = boto3.client(
            "s3",
            endpoint_url=S3_ENDPOINT,
            config=Config(signature_version=UNSIGNED, s3={"addressing_style": "path"}),
        )
        with closing(storage_from_encrypted(credentials)) as storage, closing(unsigned):
            with self.assertRaises(ClientError) as outside_scope:
                storage.head_bucket(Bucket=f"outside-tgtree-{uuid4().hex}")
            self.assertEqual(outside_scope.exception.response["ResponseMetadata"]["HTTPStatusCode"], 403)
            storage.put_object(Bucket=S3_BUCKET, Key=key, Body=payload)
            try:
                body = storage.get_object(Bucket=S3_BUCKET, Key=key)["Body"]
                with closing(body):
                    self.assertEqual(body.read(), payload)
                with self.assertRaises(ClientError) as denied:
                    unsigned.get_object(Bucket=S3_BUCKET, Key=key)
                self.assertEqual(denied.exception.response["ResponseMetadata"]["HTTPStatusCode"], 403)
            finally:
                storage.delete_object(Bucket=S3_BUCKET, Key=key)


if __name__ == "__main__":
    main()
