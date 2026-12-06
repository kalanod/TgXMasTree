from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.api.routers.onboarding import read_configuration
from app.api.security import NO_STORE
from app.services.scene import ASSET_ROOT, ROOM_ART, TREE_CAPACITY, TREE_HEIGHT, TREE_WIDTH, load_slots, telegram_qr
from common.scene_settings import RoomScene


router = APIRouter()
SCENE_TEMPLATE = Environment(
    loader=FileSystemLoader(ASSET_ROOT / "templates"),
    autoescape=select_autoescape(),
).get_template("tree.html")

# Each entry selects a local poster and whether the preview also plays its clip.
SAMPLES = {
    2: ("portrait", False),
    6: ("cat", False),
    8: ("portrait", True),
    10: ("sparkler", False),
    12: ("cat", False),
    14: ("cat", True),
    16: ("sparkler", False),
    18: ("sparkler", True),
    23: ("portrait", False),
}


@router.get("/", response_class=HTMLResponse)
def tree_screen(request: Request, preview: bool = False, room: RoomScene | None = None) -> HTMLResponse:
    config = read_configuration(request)
    snapshot = request.app.state.tree_updates.latest
    return HTMLResponse(
        SCENE_TEMPLATE.render(
            bot_username=config.username if config else None,
            preview=preview,
            samples=SAMPLES if preview else {},
            slots=load_slots(),
            tree_width=TREE_WIDTH,
            tree_height=TREE_HEIGHT,
            capacity=TREE_CAPACITY if preview else snapshot["capacity"],
            snow_wind=snapshot["snow_wind"],
            room_scene=room if preview and room is not None else RoomScene(snapshot["room"]),
            rooms=ROOM_ART,
        ),
        headers=NO_STORE,
    )


@router.get("/scene/telegram-qr.svg", include_in_schema=False)
def bot_qr(request: Request) -> Response:
    config = read_configuration(request)
    if config is None:
        raise HTTPException(404, "Бот ещё не настроен.", headers=NO_STORE)
    return Response(
        telegram_qr(f"https://t.me/{config.username}"),
        media_type="image/svg+xml",
        headers=NO_STORE,
    )
