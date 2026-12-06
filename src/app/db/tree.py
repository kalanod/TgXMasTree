from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Connection, delete, func, select, true, update
from sqlalchemy.orm import Session

from app.db.admin import active_moderation
from app.db.connection import insert_for
from app.db.models import (
    BotConfiguration, InstallationSettings, RetiredMedia, TreeCommand, TreeOrnament, TreeSlot, TreeState,
)


def seed_tree(connection: Connection, slots: list[dict[str, int]]) -> None:
    insert = insert_for(connection)
    connection.execute(insert(TreeState).values(id=1, revision=0).on_conflict_do_nothing())
    connection.execute(insert(TreeSlot).values(slots).on_conflict_do_nothing())


def lock_tree(session: Session) -> TreeState:
    return session.scalars(select(TreeState).where(TreeState.id == 1).with_for_update()).one()


def resolve_command(session: Session, key: str) -> TreeCommand | None:
    return session.get(TreeCommand, key)


def find_ornament(session: Session, owner_id: int) -> TreeOrnament | None:
    return session.get(TreeOrnament, owner_id)


def find_ornament_by_media(session: Session, media_id: UUID | None) -> TreeOrnament | None:
    return session.scalar(select(TreeOrnament).where(TreeOrnament.media_id == media_id))


def moderation_ornaments(session: Session):
    return session.execute(
        select(TreeOrnament.slot_id, TreeOrnament.media_id).order_by(TreeOrnament.slot_id)
    ).all()


def set_ornament(session: Session, owner_id: int, slot_id: int, media_id: UUID) -> None:
    ornament = find_ornament(session, owner_id)
    if ornament is None:
        session.add(TreeOrnament(owner_id=owner_id, slot_id=slot_id, media_id=media_id, boomerang_ready=True))
    else:
        session.add(RetiredMedia(media_id=ornament.media_id, retired_at=datetime.now(UTC)))
        ornament.media_id = media_id
        ornament.boomerang_ready = True


def remove_ornament(session: Session, ornament: TreeOrnament) -> None:
    session.add(RetiredMedia(media_id=ornament.media_id, retired_at=datetime.now(UTC)))
    session.delete(ornament)


def record_command(session: Session, entry: TreeCommand) -> None:
    session.add(entry)


def free_slot_ids(session: Session) -> set[int]:
    return set(session.scalars(
        select(TreeSlot.id)
        .outerjoin(TreeOrnament, TreeOrnament.slot_id == TreeSlot.id)
        .where(TreeOrnament.slot_id.is_(None))
    ))


def ornament_count(session: Session) -> int:
    return session.execute(select(func.count()).select_from(TreeOrnament)).scalar_one()


def tree_capacity(session: Session) -> int:
    return session.execute(select(InstallationSettings.capacity)).scalar_one()


def tree_rows(session: Session):
    # One statement yields the revision and the matching ornament set, including an empty tree.
    return session.execute(
        select(
            TreeState.revision, InstallationSettings.max_parallel_videos, InstallationSettings.capacity,
            InstallationSettings.wind_strength, InstallationSettings.gust_strength, InstallationSettings.wind_chaos,
            InstallationSettings.room, BotConfiguration.username,
            TreeSlot.id.label("slot_id"), TreeSlot.x, TreeSlot.y, TreeSlot.diameter, TreeOrnament.media_id,
            TreeOrnament.boomerang_ready, active_moderation().label("show_ornament_numbers"),
        )
        .select_from(TreeState)
        .join(InstallationSettings, InstallationSettings.id == 1)
        .outerjoin(BotConfiguration, BotConfiguration.id == 1)
        .outerjoin(TreeOrnament, true())
        .outerjoin(TreeSlot, TreeSlot.id == TreeOrnament.slot_id)
        .where(TreeState.id == 1)
        .order_by(TreeSlot.id)
    ).all()


def upload_limit(session: Session) -> int:
    return session.scalars(select(InstallationSettings.max_upload_bytes)).one()


def media_is_active(session: Session, media_id: UUID) -> bool:
    return session.scalar(select(TreeOrnament.owner_id).where(TreeOrnament.media_id == media_id)) is not None


def pending_boomerangs(session: Session) -> list[UUID]:
    return list(session.scalars(select(TreeOrnament.media_id).where(TreeOrnament.boomerang_ready.is_(False))))


def mark_boomerang_ready(session: Session, media_id: UUID) -> bool:
    return session.scalar(
        update(TreeOrnament)
        .where(TreeOrnament.media_id == media_id, TreeOrnament.boomerang_ready.is_(False))
        .values(boomerang_ready=True)
        .returning(TreeOrnament.media_id)
    ) is not None


def retained_media_ids(session: Session, cutoff: datetime) -> set[UUID]:
    # Read both sets in one snapshot so a concurrent retirement cannot disappear between reads.
    return set(session.scalars(
        select(TreeOrnament.media_id).union(
            select(RetiredMedia.media_id).where(RetiredMedia.retired_at > cutoff)
        )
    ))


def forget_retired_media(session: Session, cutoff: datetime) -> None:
    session.execute(delete(RetiredMedia).where(RetiredMedia.retired_at <= cutoff))
