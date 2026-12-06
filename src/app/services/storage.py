import json
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from app.services.media_storage import MediaMissing
from app.utils.encryption import decrypt, encrypt
from app.utils.Settings import S3_BUCKET, S3_ENDPOINT


class S3MediaStorage:
    def __init__(self, client):
        self.client = client

    def put(self, key: str, source: Path, content_type: str) -> None:
        with source.open("rb") as data:
            self.client.put_object(Bucket=S3_BUCKET, Key=key, Body=data,
                                   ContentLength=source.stat().st_size, ContentType=content_type)

    def size(self, key: str) -> int:
        try:
            return self.client.head_object(Bucket=S3_BUCKET, Key=key)["ContentLength"]
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                raise MediaMissing(key) from None
            raise

    def open(self, key: str, byte_range: tuple[int, int] | None = None):
        options = {}
        if byte_range is not None:
            start, end = byte_range
            options["Range"] = f"bytes={start}-{end}"
        item = self.client.get_object(Bucket=S3_BUCKET, Key=key, **options)
        return item["Body"], item["ContentLength"]

    def items(self):
        for page in self.client.get_paginator("list_objects_v2").paginate(Bucket=S3_BUCKET, Prefix="tree/"):
            for item in page.get("Contents", []):
                yield item["Key"], item["LastModified"]

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=S3_BUCKET, Key=key)

    def check(self) -> None:
        self.client.head_bucket(Bucket=S3_BUCKET)


def encrypt_credentials(credentials: dict[str, str]) -> bytes:
    return encrypt(json.dumps(credentials).encode("ascii"))


def storage_from_encrypted(credentials: bytes):
    plaintext = decrypt(credentials)
    return storage_client(json.loads(plaintext))


def storage_client(credentials: dict[str, str]):
    return boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        region_name="us-east-1",
        aws_access_key_id=credentials["accessKey"],
        aws_secret_access_key=credentials["secretKey"],
        config=Config(
            connect_timeout=2,
            read_timeout=2,
            retries={"total_max_attempts": 1},
            s3={"addressing_style": "path"},
        ),
    )


def ensure_bucket(client) -> None:
    try:
        client.head_bucket(Bucket=S3_BUCKET)
    except ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
        try:
            client.create_bucket(Bucket=S3_BUCKET)
        except ClientError as creation_error:
            if creation_error.response["Error"]["Code"] != "BucketAlreadyOwnedByYou":
                raise
        client.head_bucket(Bucket=S3_BUCKET)
