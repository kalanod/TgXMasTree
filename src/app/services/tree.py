from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db import tree as repository
from app.db.connection import write_session
from app.db.models import TreeCommand
from app.services.admin import require_admin, require_moderation
from app.services.media_storage import MediaMissing, MediaStorage
from app.services.scene import SLOT_ORDER, TREE_CAPACITY
from app.services.video import make_boomerang, prepare_video


class CommandConflict(ValueError):
    pass


Action = Literal["put", "delete", "moderate"]
MediaKind = Literal["video.mp4", "boomerang.mp4", "poster.jpg"]
MEDIA_TYPES = {"video.mp4": "video/mp4", "boomerang.mp4": "video/mp4", "poster.jpg": "image/jpeg"}
MEDIA_RETENTION = timedelta(hours=1)


@dataclass(frozen=True)
class Command:
    key: str
    action: Action
    owner_id: int
    expected_media_id: UUID | None = None


@dataclass(frozen=True)
class CommandResult:
    outcome: Literal["applied", "tree_full", "stale_ornament"]
    revision: int
    slot_id: int | None = None
    media_id: str | None = None
    capacity: int = TREE_CAPACITY


def media_key(asset: UUID, kind: MediaKind) -> str:
    return f"tree/{asset}/{kind}"


class TreeService:
    def __init__(self, engine: Engine, storage: MediaStorage):
        self.engine = engine
        self.storage = storage
        self.pending_media: set[UUID] = set()
        self.pending_lock = Lock()

    def upload_limit(self) -> int:
        with Session(self.engine) as session:
            return repository.upload_limit(session)

    def previous_result(self, command: Command) -> CommandResult | None:
        with Session(self.engine) as session:
            return self._previous_result(session, command)

    @staticmethod
    def _previous_result(session: Session, command: Command) -> CommandResult | None:
        entry = repository.resolve_command(session, command.key)
        if entry is None:
            return None
        if (entry.action, entry.owner_id, entry.expected_media_id) != (
            command.action, command.owner_id, command.expected_media_id,
        ):
            raise CommandConflict("The idempotency key belongs to a different command")
        return CommandResult(**entry.result)

    def upload(self, command: Command, source: Path) -> CommandResult:
        video, boomerang, poster = prepare_video(source)
        media_id = uuid4()
        with self.pending_lock:
            self.pending_media.add(media_id)
        try:
            for kind, file in (("video.mp4", video), ("boomerang.mp4", boomerang), ("poster.jpg", poster)):
                self._save_media(media_id, kind, file)
            return self._apply(command, media_id)
        finally:
            with self.pending_lock:
                self.pending_media.remove(media_id)

    def _save_media(self, media_id: UUID, kind: MediaKind, file: Path) -> None:
        self.storage.put(media_key(media_id, kind), file, MEDIA_TYPES[kind])

    def pending_boomerangs(self) -> list[UUID]:
        with Session(self.engine) as session:
            return repository.pending_boomerangs(session)

    def complete_boomerang(self, media_id: UUID) -> bool:
        if not self.media_active(media_id):
            return False
        try:
            self.storage.size(media_key(media_id, "boomerang.mp4"))
        except MediaMissing:
            with TemporaryDirectory(prefix="tgtree-loop-") as directory:
                source = Path(directory) / "video.mp4"
                stream, _ = self.storage.open(media_key(media_id, "video.mp4"))
                with closing(stream) as body, source.open("wb") as file:
                    copyfileobj(body, file, length=64 * 1024)
                self._save_media(media_id, "boomerang.mp4", make_boomerang(source))
        with write_session(self.engine) as session:
            state = repository.lock_tree(session)
            if not repository.mark_boomerang_ready(session, media_id):
                return False
            state.revision += 1
            return True

    def delete(self, command: Command) -> CommandResult:
        return self._apply(command)

    def moderate_ornament(self, user_id: int, key: str, media_id: UUID) -> CommandResult:
        return self._apply(Command(key, "moderate", user_id, media_id))

    def _apply(self, command: Command, media_id: UUID | None = None) -> CommandResult:
        with write_session(self.engine) as session:
            if command.action == "moderate":
                require_admin(session, command.owner_id)
            state = repository.lock_tree(session)
            previous = self._previous_result(session, command)
            if previous is not None:
                return previous
            if command.action == "moderate":
                require_moderation(session, command.owner_id)
                current = repository.find_ornament_by_media(session, command.expected_media_id)
            else:
                current = repository.find_ornament(session, command.owner_id)
            capacity = repository.tree_capacity(session)
            if media_id is not None:
                if current is not None:
                    slot_id = current.slot_id
                elif repository.ornament_count(session) < capacity:
                    free_slots = repository.free_slot_ids(session)
                    slot_id = next((slot for slot in SLOT_ORDER if slot in free_slots), None)
                else:
                    slot_id = None
                if slot_id is None:
                    result = CommandResult("tree_full", state.revision, capacity=capacity)
                else:
                    repository.set_ornament(session, command.owner_id, slot_id, media_id)
                    state.revision += 1
                    result = CommandResult("applied", state.revision, slot_id, str(media_id), capacity)
            elif current is None or current.media_id != command.expected_media_id:
                result = CommandResult("stale_ornament", state.revision, capacity=capacity)
            else:
                repository.remove_ornament(session, current)
                state.revision += 1
                result = CommandResult("applied", state.revision, current.slot_id, str(current.media_id), capacity)
            repository.record_command(session, TreeCommand(
                key=command.key, action=command.action, owner_id=command.owner_id,
                expected_media_id=command.expected_media_id, result=asdict(result),
            ))
            return result

    def snapshot(self) -> dict:
        with Session(self.engine) as session:
            rows = repository.tree_rows(session)
        first = rows[0]
        return {
            "revision": first.revision,
            "max_parallel_videos": first.max_parallel_videos,
            "bot_username": first.username,
            "capacity": first.capacity,
            "room": first.room,
            "show_ornament_numbers": first.show_ornament_numbers,
            "snow_wind": {
                "wind_strength": first.wind_strength,
                "gust_strength": first.gust_strength,
                "wind_chaos": first.wind_chaos,
            },
            "ornaments": [
                {
                    "slot_id": row.slot_id, "x": row.x, "y": row.y, "diameter": row.diameter,
                    "video_url": f"/media/{row.media_id}/{'boomerang.mp4' if row.boomerang_ready else 'video.mp4'}",
                    "poster_url": f"/media/{row.media_id}/poster.jpg",
                }
                for row in rows if row.media_id is not None
            ],
        }

    def media_active(self, media_id: UUID) -> bool:
        with Session(self.engine) as session:
            return repository.media_is_active(session, media_id)

    def cleanup(self) -> None:
        cutoff = datetime.now(UTC) - MEDIA_RETENTION
        candidates: list[tuple[str, UUID]] = []
        for key, modified in self.storage.items():
            if modified > cutoff:
                continue
            segments = key.split("/")
            if len(segments) == 3 and segments[2] in MEDIA_TYPES:
                try:
                    candidates.append((key, UUID(segments[1])))
                except ValueError:
                    continue
        with self.pending_lock:
            protected = self.pending_media.copy()
        with Session(self.engine) as session:
            protected.update(repository.retained_media_ids(session, cutoff))
        for key, media_id in candidates:
            if media_id not in protected:
                self.storage.delete(key)
        with write_session(self.engine) as session:
            repository.forget_retired_media(session, cutoff)
