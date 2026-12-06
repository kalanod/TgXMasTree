from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from qrcode import make
from qrcode.image.svg import SvgPathFillImage

from common.scene_settings import RoomScene


ASSET_ROOT = Path(__file__).resolve().parents[1]
TREE_WIDTH = 1024
TREE_HEIGHT = 1536
# Start in the middle and spread across the crown before filling adjacent branches.
SLOT_ORDER = (13, 4, 19, 3, 16, 10, 22, 6, 12, 24, 1, 18, 8, 15, 21, 5, 14, 20, 2, 11, 23, 7, 9, 17)
TREE_CAPACITY = len(SLOT_ORDER)


@dataclass(frozen=True)
class RoomArt:
    asset: str
    panes: str
    snow_bounds: tuple[int, int, int, int]
    lamp_pool: tuple[int, int, int, int]
    lamp_shade: tuple[int, int, int, int]


ROOM_ART = {
    RoomScene.SOVIET: RoomArt(
        asset="room.webp?v=2",
        panes=("M247 98 H390 V256 H248 Z M249 265 H390 V499 H252 Z "
               "M433 98 H547 L545 257 H434 Z M434 265 H545 L541 498 H435 Z"),
        snow_bounds=(247, 98, 300, 401),
        lamp_pool=(125, 369, 162, 250),
        lamp_shade=(124, 326, 77, 86),
    ),
    RoomScene.MODERN: RoomArt(
        asset="room-modern.webp",
        panes=("M152 127 H354 V514 H320 V485 H289 V491 H253 V513 H245 V481 "
               "L233 464 L212 449 L188 437 L162 440 L152 448 Z M376 127 H576 V514 H376 Z"),
        snow_bounds=(152, 127, 424, 387),
        lamp_pool=(1269, 397, 131, 175),
        lamp_shade=(1270, 343, 64, 46),
    ),
}


class SceneSlot(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    id: int = Field(gt=0)
    x: int = Field(gt=0, lt=TREE_WIDTH)
    y: int = Field(gt=0, lt=TREE_HEIGHT)
    diameter: int = Field(gt=0, le=TREE_WIDTH)


@lru_cache(maxsize=1)
def load_slots() -> tuple[SceneSlot, ...]:
    layout = ASSET_ROOT / "scene_layout.json"
    slots = TypeAdapter(tuple[SceneSlot, ...]).validate_json(layout.read_bytes())
    if len(slots) != TREE_CAPACITY or {slot.id for slot in slots} != set(SLOT_ORDER):
        raise ValueError(f"The scene must provide the {TREE_CAPACITY} designated ornament slots.")
    if any(
        slot.x - slot.diameter / 2 < 0
        or slot.x + slot.diameter / 2 > TREE_WIDTH
        or slot.y + 1.21 * slot.diameter > TREE_HEIGHT
        for slot in slots
    ):
        raise ValueError("An ornament extends beyond the scene.")
    return slots


@lru_cache(maxsize=8)
def telegram_qr(url: str) -> bytes:
    return make(url, image_factory=SvgPathFillImage).to_string()
