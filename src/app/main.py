import asyncio
from contextlib import asynccontextmanager, closing

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles

from app.api.errors import DependencyUnavailable, unavailable_response
from app.api.routers.admin import router as admin_router
from app.api.routers.health import router as health_router
from app.api.routers.media import router as media_router
from app.api.routers.onboarding import router as onboarding_router
from app.api.routers.scene import router as scene_router
from app.api.routers.tree import router as tree_router
from app.api.routers.tree_socket import router as tree_socket_router
from app.db.connection import connect_database
from app.db.repository import read_s3_credentials
from app.services.media_storage import MediaStorage
from app.services.admin import AdminService
from app.services.scene import ASSET_ROOT, load_slots
from app.services.storage import S3MediaStorage, storage_from_encrypted
from app.services.tree import TreeService
from app.services.tree_updates import TreeUpdates
from app.utils.logger import configure_logging
from app.utils.Settings import (
    APP_PASSWORD_FILE,
    APP_ROLE,
    INTERNAL_TOKEN_FILE,
    database_url,
    load_secret,
)


@asynccontextmanager
async def serve_resources(app: FastAPI, engine, storage: MediaStorage, internal_token: str, cipher=None):
    load_slots()
    app.state.bot_authorization = f"Bearer {internal_token}".encode("ascii")
    app.state.token_cipher = cipher
    app.state.engine = engine
    app.state.admin = AdminService(engine)
    app.state.storage = storage
    app.state.video_workers = asyncio.Semaphore(2)
    app.state.tree = tree = TreeService(engine, storage)
    app.state.tree_updates = updates = TreeUpdates(tree, await run_in_threadpool(tree.snapshot))
    tasks = (
        asyncio.create_task(updates.publish_changes()),
        asyncio.create_task(updates.clean_media()),
        asyncio.create_task(updates.prepare_legacy_boomerangs(app.state.video_workers)),
    )
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    internal_token = load_secret(INTERNAL_TOKEN_FILE)
    engine = connect_database(database_url(APP_ROLE, APP_PASSWORD_FILE))
    try:
        with engine.connect() as connection:
            credentials = read_s3_credentials(connection)
        with closing(storage_from_encrypted(credentials)) as client:
            async with serve_resources(app, engine, S3MediaStorage(client), internal_token):
                yield
    finally:
        engine.dispose()


def create_app(runtime=lifespan) -> FastAPI:
    configure_logging()
    app = FastAPI(title="Telegram Tree", lifespan=runtime)
    app.add_exception_handler(DependencyUnavailable, unavailable_response)
    app.include_router(health_router)
    app.include_router(onboarding_router)
    app.include_router(admin_router)
    app.include_router(scene_router)
    app.include_router(tree_router)
    app.include_router(media_router)
    app.include_router(tree_socket_router)
    app.mount("/static", StaticFiles(directory=ASSET_ROOT / "static"), name="static")
    return app
