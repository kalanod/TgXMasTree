import asyncio
import logging
from contextlib import contextmanager

from botocore.exceptions import BotoCoreError, ClientError
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.exc import SQLAlchemyError

from app.services.tree import TreeService
from app.services.video import InvalidVideo


logger = logging.getLogger(__name__)


class TreeUpdates:
    def __init__(self, tree: TreeService, initial: dict):
        self.tree = tree
        self.latest = initial
        self.changed = asyncio.Event()
        self.subscribers: set[asyncio.Queue] = set()

    @contextmanager
    def subscribe(self):
        queue = asyncio.Queue(maxsize=1)
        queue.put_nowait(self.latest)
        self.subscribers.add(queue)
        try:
            yield queue
        finally:
            self.subscribers.remove(queue)

    async def publish_changes(self) -> None:
        while True:
            try:
                await asyncio.wait_for(self.changed.wait(), timeout=3)
            except TimeoutError:
                pass
            self.changed.clear()
            try:
                snapshot = await run_in_threadpool(self.tree.snapshot)
            except SQLAlchemyError:
                logger.warning("Could not refresh the tree snapshot")
                continue
            if snapshot["revision"] < self.latest["revision"] or snapshot == self.latest:
                continue
            self.latest = snapshot
            for queue in self.subscribers:
                if queue.full():
                    queue.get_nowait()
                queue.put_nowait(snapshot)

    async def clean_media(self) -> None:
        while True:
            await asyncio.sleep(60)
            try:
                await run_in_threadpool(self.tree.cleanup)
            except (OSError, SQLAlchemyError, BotoCoreError, ClientError) as error:
                logger.warning("Media cleanup will retry (%s)", type(error).__name__)

    async def prepare_legacy_boomerangs(self, workers: asyncio.Semaphore) -> None:
        while True:
            try:
                media_ids = await run_in_threadpool(self.tree.pending_boomerangs)
            except SQLAlchemyError:
                logger.warning("Could not read the list of videos awaiting boomerang conversion")
                media_ids = []
            for media_id in media_ids:
                try:
                    async with workers:
                        if await run_in_threadpool(self.tree.complete_boomerang, media_id):
                            self.changed.set()
                except (InvalidVideo, OSError, SQLAlchemyError, BotoCoreError, ClientError) as error:
                    logger.warning("Boomerang conversion will retry (%s)", type(error).__name__)
            await asyncio.sleep(60)
