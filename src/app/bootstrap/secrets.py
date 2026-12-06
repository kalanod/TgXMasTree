import json
import logging
import os
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet

from app.utils.logger import configure_logging
from app.utils.Settings import (
    ADMIN_PASSWORD_FILE,
    APP_PASSWORD_FILE,
    ENCRYPTION_KEY_FILE,
    INTERNAL_TOKEN_FILE,
    MIGRATION_PASSWORD_FILE,
    S3_BUCKET,
    S3_IDENTITIES_FILE,
)


APP_UID = 10001
SEAWEED_UID = 1000  # seaweed user in the pinned SeaweedFS image


def write_once(path: Path, value: str, *, owner: int = APP_UID, mode: int = 0o400) -> None:
    if path.exists():
        return
    with NamedTemporaryFile(dir=path.parent, encoding="ascii", mode="w", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(value)
            file.flush()
            os.fchown(file.fileno(), owner, APP_UID)
            os.fchmod(file.fileno(), mode)
            os.fsync(file.fileno())
            try:
                # Publish complete files without replacing a credential from an earlier run.
                os.link(temporary, path)
            except FileExistsError:
                pass
        finally:
            temporary.unlink()


def s3_config() -> str:
    identities = [
        {
            "name": name,
            "credentials": [{"accessKey": secrets.token_hex(16), "secretKey": secrets.token_urlsafe(32)}],
            "actions": actions,
        }
        for name, actions in (
            ("bootstrap", ["Admin", "Read", "Write", "List"]),
            ("app", [f"{action}:{S3_BUCKET}" for action in ("Read", "Write", "List")]),
        )
    ]
    return json.dumps({"identities": identities})


def main() -> None:
    configure_logging()
    for path in (ADMIN_PASSWORD_FILE, MIGRATION_PASSWORD_FILE, APP_PASSWORD_FILE, INTERNAL_TOKEN_FILE):
        write_once(path, secrets.token_urlsafe(32))
    write_once(ENCRYPTION_KEY_FILE, Fernet.generate_key().decode("ascii"))
    write_once(S3_IDENTITIES_FILE, s3_config(), owner=SEAWEED_UID, mode=0o440)
    logging.getLogger(__name__).info("Installation credentials are available")


if __name__ == "__main__":
    main()
