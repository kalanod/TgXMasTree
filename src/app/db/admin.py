from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db.models import AdminAttempt, InstallationSettings, ModerationSession, TelegramRole
from app.db.connection import insert_for


class Role(StrEnum):
    ADMIN = "admin"


def has_role(session: Session, user_id: int, role: Role) -> bool:
    return session.get(TelegramRole, (user_id, role)) is not None


def grant_role(session: Session, user_id: int, role: Role) -> None:
    session.execute(insert_for(session)(TelegramRole).values(user_id=user_id, role=role).on_conflict_do_nothing())


def active_moderation(user_id: int | None = None):
    statement = select(ModerationSession.user_id).where(ModerationSession.expires_at > datetime.now(UTC))
    if user_id is not None:
        statement = statement.where(ModerationSession.user_id == user_id)
    return statement.exists()


def open_moderation(session: Session, user_id: int, duration: timedelta) -> None:
    expires_at = datetime.now(UTC) + duration
    session.execute(
        insert_for(session)(ModerationSession).values(user_id=user_id, expires_at=expires_at)
        .on_conflict_do_update(index_elements=[ModerationSession.user_id], set_={"expires_at": expires_at})
    )


def close_moderation(session: Session, user_id: int) -> None:
    session.execute(delete(ModerationSession).where(ModerationSession.user_id == user_id))


def lock_attempt(session: Session, user_id: int, expires_at: datetime) -> AdminAttempt:
    session.execute(
        insert_for(session)(AdminAttempt).values(user_id=user_id, failures=0, expires_at=expires_at).on_conflict_do_nothing()
    )
    return session.get_one(AdminAttempt, user_id, with_for_update=True)


def admin_secret_hash(session: Session, *, lock: bool = False) -> bytes | None:
    statement = select(InstallationSettings.admin_secret_hash).where(InstallationSettings.id == 1)
    if lock:
        statement = statement.with_for_update(read=True)
    return session.execute(statement).scalar_one()


def write_admin_secret(session: Session, secret_hash: bytes) -> None:
    session.execute(update(InstallationSettings).where(InstallationSettings.id == 1).values(
        admin_secret_hash=secret_hash,
    ))
