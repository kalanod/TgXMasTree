from secrets import compare_digest

from fastapi import HTTPException, Request


NO_STORE = {"Cache-Control": "no-store"}


def require_bot(request: Request) -> None:
    authorization = request.headers.get("authorization", "").encode("latin-1")
    if not compare_digest(authorization, request.app.state.bot_authorization):
        raise HTTPException(401, "unauthorized", headers={**NO_STORE, "WWW-Authenticate": "Bearer"})
