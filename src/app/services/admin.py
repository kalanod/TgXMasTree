from datetime import UTC, datetime, timedelta
from hashlib import scrypt
from secrets import compare_digest, token_bytes
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db import admin as repository
from app.db.admin import Role
from app.db.connection import write_session
from app.db.repository import scene_settings
from app.db.tree import lock_tree, moderation_ornaments, ornament_count
from common.moderation import ModerationMenu, ModerationOrnament
from common.scene_settings import SETTING_RANGES, AdminAccess, RoomChange, SceneSettings, Setting, SettingChange


MAX_ATTEMPTS = 5
ATTEMPT_WINDOW = timedelta(minutes=5)
MODERATION_WINDOW = timedelta(minutes=5)
MAX_SECRET_BYTES = 256
SALT_BYTES = 16


class AdminError(ValueError):
    pass


class InvalidAdminSecret(AdminError):
    pass


class RoleRequired(AdminError):
    pass


class ModerationExpired(AdminError):
    pass


class SettingOutOfRange(AdminError):
    pass


class StaleSetting(AdminError):
    pass


class CapacityOccupied(AdminError):
    pass


def _secret_digest(secret: bytes, salt: bytes) -> bytes:
    return scrypt(secret, salt=salt, n=2**14, r=8, p=2, dklen=32)


def hash_admin_secret(secret: str) -> bytes:
    raw = secret.strip().encode("utf-8")
    if not 1 <= len(raw) <= MAX_SECRET_BYTES:
        raise InvalidAdminSecret("Введите непустое секретное слово длиной до 256 байт.")
    salt = token_bytes(SALT_BYTES)
    return salt + _secret_digest(raw, salt)


def _verify_secret(secret: str, stored: bytes) -> bool:
    try:
        raw = secret.strip().encode("utf-8")
    except UnicodeEncodeError:
        return False
    if not 1 <= len(raw) <= MAX_SECRET_BYTES:
        return False
    salt, digest = stored[:SALT_BYTES], stored[SALT_BYTES:]
    return compare_digest(_secret_digest(raw, salt), digest)


def _admin_access(session: Session) -> AdminAccess:
    return AdminAccess(status="admin", settings=SceneSettings.model_validate(scene_settings(session)))


def require_admin(session: Session, user_id: int) -> None:
    if not repository.has_role(session, user_id, Role.ADMIN):
        raise RoleRequired


def require_moderation(session: Session, user_id: int) -> None:
    if not session.scalar(repository.active_moderation(user_id).select()):
        raise ModerationExpired


def _moderation_menu(session: Session) -> ModerationMenu:
    return ModerationMenu(ornaments=[
        ModerationOrnament.model_validate(row) for row in moderation_ornaments(session)
    ])


class AdminService:
    def __init__(self, engine: Engine):
        self.engine = engine

    def access(self, user_id: int) -> AdminAccess:
        with Session(self.engine) as session:
            if repository.has_role(session, user_id, Role.ADMIN):
                return _admin_access(session)
            status = "disabled" if repository.admin_secret_hash(session) is None else "secret_required"
            return AdminAccess(status=status)

    def claim(self, user_id: int, secret: str) -> AdminAccess:
        with write_session(self.engine) as session:
            if repository.has_role(session, user_id, Role.ADMIN):
                return _admin_access(session)
            stored = repository.admin_secret_hash(session, lock=True)
            if stored is None:
                return AdminAccess(status="disabled")
            now = datetime.now(UTC)
            attempt = repository.lock_attempt(session, user_id, now + ATTEMPT_WINDOW)
            if repository.has_role(session, user_id, Role.ADMIN):
                return _admin_access(session)
            expires_at = attempt.expires_at
            if (expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=UTC)) <= now:
                attempt.failures = 0
                attempt.expires_at = now + ATTEMPT_WINDOW
            if attempt.failures >= MAX_ATTEMPTS:
                return AdminAccess(status="try_later")
            if not _verify_secret(secret, stored):
                attempt.failures += 1
                return AdminAccess(status="wrong_secret")
            repository.grant_role(session, user_id, Role.ADMIN)
            attempt.failures = 0
            return _admin_access(session)

    def change_setting(self, user_id: int, change: SettingChange | RoomChange) -> SceneSettings:
        with write_session(self.engine) as session:
            require_admin(session, user_id)
            setting, expected, value = change.setting, change.expected, change.value
            if isinstance(change, SettingChange):
                limits = SETTING_RANGES[change.setting]
                if not limits.minimum <= change.value <= limits.maximum:
                    raise SettingOutOfRange
            state = lock_tree(session)
            settings = scene_settings(session)
            current = getattr(settings, setting)
            if current != value:
                if current != expected:
                    raise StaleSetting
                if change.setting is Setting.CAPACITY and change.value < ornament_count(session):
                    raise CapacityOccupied
                setattr(settings, setting, value)
                state.revision += 1
            return SceneSettings.model_validate(settings)

    def set_moderation(self, user_id: int, active: bool) -> ModerationMenu:
        with write_session(self.engine) as session:
            require_admin(session, user_id)
            lock_tree(session)
            if not active:
                repository.close_moderation(session, user_id)
                return ModerationMenu(ornaments=[])
            repository.open_moderation(session, user_id, MODERATION_WINDOW)
            return _moderation_menu(session)

    def moderation_menu(self, user_id: int) -> ModerationMenu:
        with Session(self.engine) as session:
            require_admin(session, user_id)
            require_moderation(session, user_id)
            return _moderation_menu(session)
