import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect


router = APIRouter()


async def _send(websocket: WebSocket, queue: asyncio.Queue) -> None:
    while True:
        snapshot = await queue.get()
        await asyncio.wait_for(websocket.send_json(snapshot), timeout=10)


async def _wait_for_disconnect(websocket: WebSocket) -> None:
    async for _ in websocket.iter_text():
        # The socket is read-only. Consume messages so disconnects are observed.
        pass


@router.websocket("/ws/tree")
async def tree_socket(websocket: WebSocket) -> None:
    await websocket.accept()
    with websocket.app.state.tree_updates.subscribe() as queue:
        sender = asyncio.create_task(_send(websocket, queue))
        receiver = asyncio.create_task(_wait_for_disconnect(websocket))
        try:
            done, _ = await asyncio.wait((sender, receiver), return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except WebSocketDisconnect:
            pass
        except TimeoutError:
            await websocket.close(code=1011)
        finally:
            sender.cancel()
            receiver.cancel()
            await asyncio.gather(sender, receiver, return_exceptions=True)
