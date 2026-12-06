from sqlalchemy import Connection, select, update
from sqlalchemy.orm import Session, load_only

from app.db.models import BotConfiguration, InstallationSettings
from app.db.connection import insert_for


def initialize_settings(connection: Connection, s3_credentials: bytes) -> None:
    statement = insert_for(connection)(InstallationSettings).values(
        id=1,
        max_upload_bytes=20_000_000,
        max_parallel_videos=3,
        s3_credentials=s3_credentials,
    )
    connection.execute(statement.on_conflict_do_nothing(index_elements=["id"]))


def read_s3_credentials(connection: Connection) -> bytes:
    return connection.execute(select(InstallationSettings.s3_credentials)).scalar_one()


def scene_settings(session: Session) -> InstallationSettings:
    return session.get_one(InstallationSettings, 1, options=[load_only(
        InstallationSettings.capacity, InstallationSettings.wind_strength, InstallationSettings.gust_strength,
        InstallationSettings.wind_chaos, InstallationSettings.max_parallel_videos, InstallationSettings.room,
    )])


def read_bot_configuration(session: Session) -> BotConfiguration | None:
    return session.get(BotConfiguration, 1)


def write_bot_configuration(session: Session, config: BotConfiguration) -> bool:
    values = {
        "revision": config.revision,
        "telegram_id": config.telegram_id,
        "username": config.username,
        "public_url": config.public_url,
        "encrypted_token": config.encrypted_token,
    }
    if config.revision == 1:
        statement = insert_for(session)(BotConfiguration).values(id=1, **values).on_conflict_do_nothing()
    else:
        statement = (
            update(BotConfiguration)
            .where(BotConfiguration.id == 1, BotConfiguration.revision == config.revision - 1)
            .values(**values)
        )
    return session.execute(statement.returning(BotConfiguration.id)).scalar_one_or_none() is not None
