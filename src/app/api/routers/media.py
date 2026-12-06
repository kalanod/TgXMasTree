import logging
import re
from uuid import UUID

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.background import BackgroundTask

from app.api.errors import DependencyUnavailable
from app.api.security import NO_STORE
from app.services.tree import MEDIA_TYPES, MediaKind, media_key


router = APIRouter()
logger = logging.getLogger(__name__)
BYTE_RANGE = re.compile(r"bytes=([0-9]{0,20})-([0-9]{0,20})", re.IGNORECASE)


def _resolve_range(value: str, size: int) -> tuple[int, int] | None:
    match = BYTE_RANGE.fullmatch(value)
    if match is None or not any(match.groups()):
        return None
    first, last = match.groups()
    if not first:
        suffix = int(last)
        if suffix == 0:
            raise ValueError
        return max(size - suffix, 0), size - 1
    start = int(first)
    end = min(int(last), size - 1) if last else size - 1
    if start > end:
        raise ValueError
    return start, end


def _stream(body, remaining: int):
    try:
        while remaining:
            chunk = body.read(min(remaining, 64 * 1024))
            if not chunk:
                return
            remaining -= len(chunk)
            yield chunk
    finally:
        body.close()


@router.api_route("/media/{media_id}/{kind}", methods=["GET", "HEAD"], include_in_schema=False)
def media(request: Request, media_id: UUID, kind: MediaKind) -> Response:
    tree = request.app.state.tree
    try:
        if not tree.media_active(media_id):
            raise HTTPException(404, "media_not_found", headers=NO_STORE)

        key = media_key(media_id, kind)
        etag = f'"{media_id}-{kind}"'
        headers = {
            "Cache-Control": "private, max-age=300, immutable",
            "ETag": etag,
            "Accept-Ranges": "bytes",
        }
        client_tags = request.headers.get("if-none-match", "").split(",")
        if any(tag.strip().removeprefix("W/") in {"*", etag} for tag in client_tags):
            return Response(status_code=304, headers=headers)
        if request.method == "HEAD":
            size = tree.storage.size(key)
            headers["Content-Length"] = str(size)
            return Response(headers=headers, media_type=MEDIA_TYPES[kind])
        byte_range = None
        range_header = request.headers.get("range", "")
        if range_header and request.headers.get("if-range", etag) == etag:
            total_size = tree.storage.size(key)
            try:
                byte_range = _resolve_range(range_header, total_size)
            except ValueError:
                return Response(status_code=416, headers={**NO_STORE, "Content-Range": f"bytes */{total_size}"})
        body, size = tree.storage.open(key, byte_range)
        status = 206 if byte_range else 200
        if byte_range is not None:
            start, end = byte_range
            headers["Content-Range"] = f"bytes {start}-{end}/{total_size}"
        headers["Content-Length"] = str(size)
        return StreamingResponse(
            _stream(body, size), status_code=status, media_type=MEDIA_TYPES[kind],
            headers=headers, background=BackgroundTask(body.close),
        )
    except (OSError, SQLAlchemyError, BotoCoreError, ClientError) as error:
        logger.warning("Media could not be served (%s)", type(error).__name__)
        raise DependencyUnavailable from None
