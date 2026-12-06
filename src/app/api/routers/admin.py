from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.api.errors import DependencyUnavailable
from app.api.schemas.admin import AdminClaim, ModerationChange
from app.api.schemas.tree import IdempotencyKey, OwnerID
from app.api.security import NO_STORE, require_bot
from app.services.admin import CapacityOccupied, ModerationExpired, RoleRequired, SettingOutOfRange, StaleSetting
from app.services.tree import CommandConflict, CommandResult
from common.moderation import ModerationMenu
from common.scene_settings import AdminAccess, RoomChange, SceneSettings, SettingChange


def private_admin_transport(response: Response) -> None:
    response.headers.update(NO_STORE)


router = APIRouter(
    prefix="/internal/admin", include_in_schema=False,
    dependencies=[Depends(require_bot), Depends(private_admin_transport)],
)


@router.get("/{owner_id}", response_model=AdminAccess)
def admin_access(request: Request, owner_id: OwnerID) -> AdminAccess:
    try:
        return request.app.state.admin.access(owner_id)
    except SQLAlchemyError:
        raise DependencyUnavailable from None


@router.post("/{owner_id}/claim", response_model=AdminAccess)
async def claim_admin(request: Request, owner_id: OwnerID) -> AdminAccess:
    try:
        claim = AdminClaim.model_validate_json(await request.body())
    except ValidationError:
        raise HTTPException(422, "invalid_admin_secret", headers=NO_STORE) from None
    try:
        return await run_in_threadpool(request.app.state.admin.claim, owner_id, claim.secret.get_secret_value())
    except SQLAlchemyError:
        raise DependencyUnavailable from None


@router.put("/{owner_id}/settings", response_model=SceneSettings)
def change_setting(request: Request, owner_id: OwnerID, change: SettingChange | RoomChange) -> SceneSettings:
    try:
        settings = request.app.state.admin.change_setting(owner_id, change)
    except RoleRequired:
        raise HTTPException(403, "admin_required", headers=NO_STORE) from None
    except CapacityOccupied:
        raise HTTPException(409, "capacity_occupied", headers=NO_STORE) from None
    except StaleSetting:
        raise HTTPException(409, "setting_changed", headers=NO_STORE) from None
    except SettingOutOfRange:
        raise HTTPException(422, "setting_out_of_range", headers=NO_STORE) from None
    except SQLAlchemyError:
        raise DependencyUnavailable from None
    request.app.state.tree_updates.changed.set()
    return settings


@router.put("/{owner_id}/moderation", response_model=ModerationMenu)
def set_moderation(request: Request, owner_id: OwnerID, change: ModerationChange) -> ModerationMenu:
    try:
        menu = request.app.state.admin.set_moderation(owner_id, change.active)
    except RoleRequired:
        raise HTTPException(403, "admin_required", headers=NO_STORE) from None
    except SQLAlchemyError:
        raise DependencyUnavailable from None
    request.app.state.tree_updates.changed.set()
    return menu


@router.get("/{owner_id}/moderation", response_model=ModerationMenu)
def moderation_menu(request: Request, owner_id: OwnerID) -> ModerationMenu:
    try:
        return request.app.state.admin.moderation_menu(owner_id)
    except RoleRequired:
        raise HTTPException(403, "admin_required", headers=NO_STORE) from None
    except ModerationExpired:
        raise HTTPException(409, "moderation_expired", headers=NO_STORE) from None
    except SQLAlchemyError:
        raise DependencyUnavailable from None


@router.delete("/{owner_id}/moderation/{media_id}", response_model=CommandResult)
def moderate_ornament(request: Request, owner_id: OwnerID, media_id: UUID, key: IdempotencyKey) -> CommandResult:
    try:
        result = request.app.state.tree.moderate_ornament(owner_id, key, media_id)
    except RoleRequired:
        raise HTTPException(403, "admin_required", headers=NO_STORE) from None
    except ModerationExpired:
        raise HTTPException(409, "moderation_expired", headers=NO_STORE) from None
    except CommandConflict:
        raise HTTPException(409, "idempotency_key_conflict", headers=NO_STORE) from None
    except SQLAlchemyError:
        raise DependencyUnavailable from None
    request.app.state.tree_updates.changed.set()
    return result
