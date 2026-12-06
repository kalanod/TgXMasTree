import logging
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import SQLAlchemyError
from starlette.requests import ClientDisconnect

from app.api.errors import DependencyUnavailable
from app.api.schemas.tree import IdempotencyKey, OwnerID
from app.api.security import NO_STORE, require_bot
from app.services.tree import Command, CommandConflict, CommandResult
from app.services.video import InvalidVideo


logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/internal/tree/ornaments", include_in_schema=False, dependencies=[Depends(require_bot)],
)


def _result_response(result: CommandResult) -> JSONResponse:
    status = 200 if result.outcome == "applied" else 409
    return JSONResponse(asdict(result), status_code=status, headers=NO_STORE)


async def _write_upload(request: Request, filename: Path, limit: int) -> None:
    total = 0
    with filename.open("wb") as file:
        async for chunk in request.stream():
            total += len(chunk)
            if total > limit:
                raise HTTPException(413, "video_too_large")
            file.write(chunk)
    if total == 0:
        raise HTTPException(422, "invalid_video")


@router.get("/{owner_id}/upload-result")
def upload_result(request: Request, owner_id: OwnerID, key: IdempotencyKey) -> Response:
    try:
        result = request.app.state.tree.previous_result(Command(key, "put", owner_id))
    except CommandConflict:
        raise HTTPException(409, "idempotency_key_conflict") from None
    except SQLAlchemyError:
        raise DependencyUnavailable from None
    return _result_response(result) if result is not None else Response(status_code=204, headers=NO_STORE)


@router.put("/{owner_id}")
async def upload_ornament(request: Request, owner_id: OwnerID, key: IdempotencyKey) -> JSONResponse:
    tree = request.app.state.tree
    command = Command(key, "put", owner_id)
    try:
        result = await run_in_threadpool(tree.previous_result, command)
        if result is not None:
            return _result_response(result)
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if content_type not in {"video/mp4", "application/octet-stream"}:
            raise HTTPException(415, "expected_mp4")
        limit = await run_in_threadpool(tree.upload_limit)
        length = request.headers.get("content-length")
        if length is not None and int(length) > limit:
            raise HTTPException(413, "video_too_large")
        with TemporaryDirectory(prefix="tgtree-") as directory:
            filename = Path(directory) / "upload.mp4"
            await _write_upload(request, filename, limit)
            async with request.app.state.video_workers:
                result = await run_in_threadpool(tree.upload, command, filename)
        request.app.state.tree_updates.changed.set()
        return _result_response(result)
    except InvalidVideo:
        raise HTTPException(422, "invalid_video") from None
    except ClientDisconnect:
        raise HTTPException(400, "incomplete_upload") from None
    except CommandConflict:
        raise HTTPException(409, "idempotency_key_conflict") from None
    except (OSError, SQLAlchemyError, BotoCoreError, ClientError) as error:
        logger.warning("Ornament upload could not finish (%s)", type(error).__name__)
        raise DependencyUnavailable from None


@router.delete("/{owner_id}/{media_id}")
async def delete_ornament(
    request: Request, owner_id: OwnerID, media_id: UUID, key: IdempotencyKey,
) -> JSONResponse:
    command = Command(key, "delete", owner_id, media_id)
    try:
        result = await run_in_threadpool(request.app.state.tree.delete, command)
    except CommandConflict:
        raise HTTPException(409, "idempotency_key_conflict") from None
    except SQLAlchemyError:
        logger.warning("Ornament removal could not finish")
        raise DependencyUnavailable from None
    request.app.state.tree_updates.changed.set()
    return _result_response(result)
