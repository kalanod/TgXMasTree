import json
import logging
from contextlib import closing
from pathlib import Path

from alembic import command
from alembic.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from cryptography.fernet import InvalidToken
from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError

from app.db.connection import connect_database
from app.db.repository import initialize_settings, read_s3_credentials
from app.db.tree import seed_tree
from app.services.scene import load_slots
from app.services.storage import (
    encrypt_credentials,
    ensure_bucket,
    storage_client,
    storage_from_encrypted,
)
from app.utils.logger import configure_logging
from app.utils.Settings import (
    ADMIN_PASSWORD_FILE,
    APP_PASSWORD_FILE,
    APP_ROLE,
    MIGRATION_PASSWORD_FILE,
    MIGRATION_ROLE,
    POSTGRES_ADMIN,
    S3_BUCKET,
    S3_IDENTITIES_FILE,
    ConfigurationError,
    database_url,
    load_secret,
)


logger = logging.getLogger(__name__)


def ensure_database_role(connection: Connection, role: str, password_file: Path) -> None:
    connection.execute(
        text("SELECT set_config('tgtree.bootstrap_password', :password, true)"),
        {"password": load_secret(password_file)},
    )
    # Role names are internal constants. PostgreSQL itself quotes the password.
    connection.exec_driver_sql(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                EXECUTE 'CREATE ROLE {role} LOGIN PASSWORD ' ||
                    quote_literal(current_setting('tgtree.bootstrap_password'));
            END IF;
        END
        $$
        """
    )


def initialize_database_roles() -> None:
    engine = connect_database(database_url(POSTGRES_ADMIN, ADMIN_PASSWORD_FILE))
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(6106550)")
            ensure_database_role(connection, MIGRATION_ROLE, MIGRATION_PASSWORD_FILE)
            ensure_database_role(connection, APP_ROLE, APP_PASSWORD_FILE)
            connection.exec_driver_sql("REVOKE ALL ON DATABASE tgtree FROM PUBLIC")
            connection.exec_driver_sql("GRANT CONNECT ON DATABASE tgtree TO tgtree_migration, tgtree_app")
            connection.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS tgtree AUTHORIZATION tgtree_migration")
            connection.exec_driver_sql("GRANT USAGE ON SCHEMA tgtree TO tgtree_app")
    finally:
        engine.dispose()


def migrate_and_seed(credentials: dict[str, str]) -> None:
    engine = connect_database(database_url(MIGRATION_ROLE, MIGRATION_PASSWORD_FILE))
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(6106550)")
            config = Config()
            config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "db/migrations"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            initialize_settings(connection, encrypt_credentials(credentials))
            seed_tree(connection, [slot.model_dump() for slot in load_slots()])
    finally:
        engine.dispose()


def main() -> None:
    configure_logging()
    stage = "PostgreSQL roles"
    try:
        initialize_database_roles()
        stage = "S3 bucket"
        identities = {
            entry["name"]: entry["credentials"][0]
            for entry in json.loads(load_secret(S3_IDENTITIES_FILE))["identities"]
        }
        with closing(storage_client(identities["bootstrap"])) as storage:
            ensure_bucket(storage)
        stage = "Alembic migrations and initial settings"
        migrate_and_seed(identities["app"])
        stage = "application access to PostgreSQL and S3"
        engine = connect_database(database_url(APP_ROLE, APP_PASSWORD_FILE))
        try:
            with engine.connect() as connection:
                credentials = read_s3_credentials(connection)
            with closing(storage_from_encrypted(credentials)) as storage:
                storage.head_bucket(Bucket=S3_BUCKET)
        finally:
            engine.dispose()
    except (
        SQLAlchemyError, BotoCoreError, ClientError, ConfigurationError, InvalidToken, ValueError, KeyError,
    ) as error:
        logger.error("Provisioning failed at %s (%s)", stage, type(error).__name__)
        raise SystemExit(1) from None
    logger.info("PostgreSQL roles, migrations and S3 bucket are ready")


if __name__ == "__main__":
    main()
