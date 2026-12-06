from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt


class RoomScene(StrEnum):
    SOVIET = "soviet"
    MODERN = "modern"


class Setting(StrEnum):
    CAPACITY = "capacity"
    WIND = "wind_strength"
    GUST = "gust_strength"
    CHAOS = "wind_chaos"
    PLAYBACK = "max_parallel_videos"


@dataclass(frozen=True)
class SettingRange:
    minimum: int
    maximum: int
    step: int


SETTING_RANGES = {
    Setting.CAPACITY: SettingRange(6, 24, 1),
    Setting.WIND: SettingRange(0, 200, 25),
    Setting.GUST: SettingRange(0, 200, 25),
    Setting.CHAOS: SettingRange(0, 100, 10),
    Setting.PLAYBACK: SettingRange(1, 6, 1),
}


class SceneSettings(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, from_attributes=True)

    capacity: int
    wind_strength: int
    gust_strength: int
    wind_chaos: int
    max_parallel_videos: int
    room: RoomScene = Field(strict=False)


class SettingChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    setting: Setting
    expected: StrictInt
    value: StrictInt


class RoomChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    setting: Literal["room"]
    expected: RoomScene
    value: RoomScene


class AdminAccess(BaseModel):
    status: Literal["admin", "disabled", "secret_required", "wrong_secret", "try_later"]
    settings: SceneSettings | None = None
