from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, BigInteger, CheckConstraint, DateTime, ForeignKey, LargeBinary, SmallInteger, String, Uuid, false, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.utils.Settings import SCHEMA


class Base(DeclarativeBase):
    pass


class InstallationSettings(Base):
    __tablename__ = "installation_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="installation_settings_singleton"),
        CheckConstraint("max_upload_bytes > 0", name="installation_settings_positive_upload"),
        CheckConstraint("max_parallel_videos > 0", name="installation_settings_positive_playback"),
        CheckConstraint("room IN ('soviet', 'modern')", name="installation_settings_room"),
        CheckConstraint(
            "capacity BETWEEN 6 AND 24 AND wind_strength BETWEEN 0 AND 200 AND gust_strength BETWEEN 0 AND 200 "
            "AND wind_chaos BETWEEN 0 AND 100 AND max_parallel_videos BETWEEN 1 AND 6",
            name="installation_settings_scene_range",
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    max_upload_bytes: Mapped[int]
    max_parallel_videos: Mapped[int] = mapped_column(SmallInteger)
    s3_credentials: Mapped[bytes] = mapped_column(LargeBinary)
    capacity: Mapped[int] = mapped_column(SmallInteger, server_default=text("24"))
    wind_strength: Mapped[int] = mapped_column(SmallInteger, server_default=text("100"))
    gust_strength: Mapped[int] = mapped_column(SmallInteger, server_default=text("100"))
    wind_chaos: Mapped[int] = mapped_column(SmallInteger, server_default=text("34"))
    admin_secret_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    room: Mapped[str] = mapped_column(String(16), server_default="soviet")


class TelegramRole(Base):
    __tablename__ = "telegram_roles"
    __table_args__ = (
        CheckConstraint("user_id > 0 AND role IN ('admin')", name="telegram_role_valid"),
        {"schema": SCHEMA},
    )

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    role: Mapped[str] = mapped_column(String(16), primary_key=True)


class ModerationSession(Base):
    __tablename__ = "moderation_sessions"
    __table_args__ = (
        CheckConstraint("user_id > 0", name="moderation_session_positive_user"),
        {"schema": SCHEMA},
    )

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AdminAttempt(Base):
    __tablename__ = "admin_attempts"
    __table_args__ = (
        CheckConstraint("user_id > 0 AND failures BETWEEN 0 AND 5", name="admin_attempt_valid"),
        {"schema": SCHEMA},
    )

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    failures: Mapped[int] = mapped_column(SmallInteger)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BotConfiguration(Base):
    __tablename__ = "bot_configuration"
    __table_args__ = (
        CheckConstraint("id = 1", name="bot_configuration_singleton"),
        CheckConstraint("revision > 0", name="bot_configuration_positive_revision"),
        CheckConstraint("telegram_id > 0", name="bot_configuration_positive_telegram_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    revision: Mapped[int] = mapped_column(BigInteger)
    telegram_id: Mapped[int] = mapped_column(BigInteger)
    username: Mapped[str] = mapped_column(String(32))
    public_url: Mapped[str] = mapped_column(String(2083))
    encrypted_token: Mapped[bytes] = mapped_column(LargeBinary)


class TreeState(Base):
    __tablename__ = "tree_state"
    __table_args__ = (
        CheckConstraint("id = 1 AND revision >= 0", name="tree_state_singleton"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    revision: Mapped[int] = mapped_column(BigInteger)


class TreeSlot(Base):
    __tablename__ = "tree_slots"
    __table_args__ = (
        CheckConstraint("id > 0 AND x > 0 AND y > 0 AND diameter > 0", name="tree_slot_positive_geometry"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    x: Mapped[int] = mapped_column(SmallInteger)
    y: Mapped[int] = mapped_column(SmallInteger)
    diameter: Mapped[int] = mapped_column(SmallInteger)


class TreeOrnament(Base):
    __tablename__ = "tree_ornaments"
    __table_args__ = (
        CheckConstraint("owner_id > 0", name="tree_ornament_positive_owner"),
        {"schema": SCHEMA},
    )

    owner_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    slot_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.tree_slots.id"), unique=True)
    media_id: Mapped[UUID] = mapped_column(Uuid, unique=True)
    boomerang_ready: Mapped[bool] = mapped_column(server_default=false())


class TreeCommand(Base):
    __tablename__ = "tree_commands"
    __table_args__ = (
        CheckConstraint("owner_id > 0 AND action IN ('put', 'delete', 'moderate')", name="tree_command_identity"),
        {"schema": SCHEMA},
    )

    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    action: Mapped[str] = mapped_column(String(8))
    owner_id: Mapped[int] = mapped_column(BigInteger)
    expected_media_id: Mapped[UUID | None] = mapped_column(Uuid)
    result: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))


class RetiredMedia(Base):
    __tablename__ = "retired_media"
    __table_args__ = {"schema": SCHEMA}

    media_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    retired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
