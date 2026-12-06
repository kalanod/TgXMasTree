from pathlib import Path

from sqlalchemy import URL


SECRET_ROOT = Path("/run/tgtree")
POSTGRES_ADMIN = "postgres"
MIGRATION_ROLE = "tgtree_migration"
APP_ROLE = "tgtree_app"
SCHEMA = "tgtree"
S3_BUCKET = "tgtree-media"
S3_ENDPOINT = "http://seaweedfs:8333"

ADMIN_PASSWORD_FILE = SECRET_ROOT / "db-admin/password"
MIGRATION_PASSWORD_FILE = SECRET_ROOT / "db-migration/password"
APP_PASSWORD_FILE = SECRET_ROOT / "app/password"
ENCRYPTION_KEY_FILE = SECRET_ROOT / "app/encryption-key"
INTERNAL_TOKEN_FILE = SECRET_ROOT / "bot/internal-token"
S3_IDENTITIES_FILE = SECRET_ROOT / "s3/identities.json"


class ConfigurationError(RuntimeError):
    pass


def load_secret(path: Path) -> str:
    try:
        value = path.read_text(encoding="ascii")
    except (OSError, UnicodeError) as error:
        raise ConfigurationError(f"Cannot read required secret file: {path.name}") from error
    if not value or value != value.strip():
        raise ConfigurationError(f"Invalid secret file: {path.name}")
    return value


def database_url(role: str, password_file: Path) -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=role,
        password=load_secret(password_file),
        host="db",
        database="tgtree",
    )
