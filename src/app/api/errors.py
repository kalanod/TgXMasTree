from fastapi import Request
from fastapi.responses import JSONResponse


class DependencyUnavailable(RuntimeError):
    pass


async def unavailable_response(_request: Request, _error: DependencyUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"code": "dependency_unavailable"})
