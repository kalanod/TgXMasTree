from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Engine

from app.db.repository import initialize_settings
from app.db.tree import seed_tree
from app.services.scene import load_slots


def prepare_database(engine: Engine) -> None:
    directory = Path(__file__).with_name("migrations")
    config = Config()
    config.set_main_option("path_separator", "os")
    config.set_main_option("script_location", str(directory).replace("%", "%%"))
    config.set_main_option("version_locations", str(directory / "sqlite").replace("%", "%%"))
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        connection.commit()
        with connection.begin():
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            initialize_settings(connection, s3_credentials=b"")
            seed_tree(connection, [slot.model_dump() for slot in load_slots()])
