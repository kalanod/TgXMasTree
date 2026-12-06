from uuid import UUID

from pydantic import BaseModel, ConfigDict, PositiveInt


class ModerationOrnament(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)

    slot_id: PositiveInt
    media_id: UUID


class ModerationMenu(BaseModel):
    ornaments: list[ModerationOrnament]
