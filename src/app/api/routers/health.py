import logging

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Request
from sqlalchemy.exc import SQLAlchemyError

from app.api.errors import DependencyUnavailable
from app.api.schemas.health import ReadyStatus


router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health/ready")
def ready(request: Request) -> ReadyStatus:
    try:
        with request.app.state.engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
        request.app.state.storage.check()
    except (OSError, SQLAlchemyError, BotoCoreError, ClientError) as error:
        logger.warning("Readiness check failed (%s)", type(error).__name__)
        raise DependencyUnavailable from error
    return ReadyStatus()
