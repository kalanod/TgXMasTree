from typing import Annotated

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.exc import SQLAlchemyError

from app.api.errors import DependencyUnavailable
from app.api.schemas.bot import BotRuntimeConfiguration
from app.api.security import NO_STORE, require_bot
from app.db.models import BotConfiguration
from app.services.onboarding import configuration_token, current_configuration
from app.utils.Settings import ConfigurationError


router = APIRouter()


def read_configuration(request: Request) -> BotConfiguration | None:
    try:
        return current_configuration(request.app.state.engine)
    except SQLAlchemyError:
        raise DependencyUnavailable from None


@router.get(
    "/internal/bot/configuration", response_model=BotRuntimeConfiguration,
    include_in_schema=False, dependencies=[Depends(require_bot)],
)
def bot_configuration(
    request: Request,
    response: Response,
    after_revision: Annotated[int, Query(ge=0, lt=2**63)] = 0,
) -> BotRuntimeConfiguration | Response:
    config = read_configuration(request)
    if config is None or config.revision == after_revision:
        return Response(status_code=204, headers=NO_STORE)
    try:
        token = configuration_token(config, request.app.state.token_cipher)
    except (ConfigurationError, InvalidToken, UnicodeError):
        raise DependencyUnavailable from None
    response.headers.update(NO_STORE)
    return BotRuntimeConfiguration(
        revision=config.revision, telegram_id=config.telegram_id, token=token, public_url=config.public_url,
    )
