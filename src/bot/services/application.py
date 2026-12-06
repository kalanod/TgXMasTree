import asyncio
from typing import Literal
from uuid import UUID

from aiohttp import ClientError, ClientSession, ClientTimeout
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, SecretStr, ValidationError

from common.moderation import ModerationMenu
from common.scene_settings import AdminAccess, RoomChange, SceneSettings, SettingChange


class ApplicationUnavailable(RuntimeError):
    pass


class OrnamentRejected(ValueError):
    pass


class SettingsRejected(ValueError):
    pass


class RuntimeConfiguration(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True)

    revision: PositiveInt
    telegram_id: PositiveInt
    token: SecretStr
    public_url: str = Field(min_length=1)


class CommandResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    outcome: Literal["applied", "tree_full", "stale_ornament"]
    revision: int = Field(ge=0, strict=True)
    slot_id: PositiveInt | None
    media_id: UUID | None
    capacity: PositiveInt | None = None


class TreeApplication:
    def __init__(self, http: ClientSession, internal_token: str, origin: str = "http://app:8000"):
        self.http = http
        self.headers = {"Authorization": f"Bearer {internal_token}"}
        self.origin = origin

    async def configuration(self, revision: int) -> RuntimeConfiguration | None:
        try:
            async with self.http.get(
                self.origin + "/internal/bot/configuration",
                params={"after_revision": revision}, headers=self.headers, allow_redirects=False,
                timeout=ClientTimeout(total=5),
            ) as response:
                if response.status == 204:
                    return None
                response.raise_for_status()
                return RuntimeConfiguration.model_validate_json(await response.read())
        except (ClientError, asyncio.TimeoutError, ValidationError):
            raise ApplicationUnavailable("Не удалось получить настройки от приложения.") from None

    async def admin_access(self, owner: int) -> AdminAccess:
        return await self._admin_request("GET", str(owner), AdminAccess)

    async def claim_admin(self, owner: int, secret: str) -> AdminAccess:
        return await self._admin_request("POST", f"{owner}/claim", AdminAccess, {"secret": secret})

    async def change_setting(self, owner: int, change: SettingChange | RoomChange) -> SceneSettings:
        return await self._admin_request(
            "PUT", f"{owner}/settings", SceneSettings, change.model_dump(mode="json"),
        )

    async def set_moderation(self, owner: int, active: bool) -> ModerationMenu:
        return await self._admin_request("PUT", f"{owner}/moderation", ModerationMenu, {"active": active})

    async def moderation_menu(self, owner: int) -> ModerationMenu:
        return await self._admin_request("GET", f"{owner}/moderation", ModerationMenu)

    async def moderate_ornament(self, owner: int, media_id: UUID, key: str) -> CommandResult:
        return await self._admin_request("DELETE", f"{owner}/moderation/{media_id}", CommandResult, key=key)

    async def _admin_request[Result: BaseModel](
        self, method: str, path: str, model: type[Result], payload: dict | None = None, *, key: str | None = None,
    ) -> Result:
        headers = self.headers if key is None else {**self.headers, "Idempotency-Key": key}
        try:
            async with self.http.request(
                method, f"{self.origin}/internal/admin/{path}", json=payload, headers=headers,
                allow_redirects=False, timeout=ClientTimeout(total=5),
            ) as response:
                if response.status in (403, 409, 422):
                    error = await response.json()
                    detail = error.get("detail") if isinstance(error, dict) else None
                    raise SettingsRejected(detail if isinstance(detail, str) else "setting_out_of_range")
                response.raise_for_status()
                return model.model_validate_json(await response.read())
        except (ClientError, asyncio.TimeoutError, ValidationError):
            raise ApplicationUnavailable("Не удалось получить настройки от приложения.") from None

    async def upload_result(self, owner: int, key: str) -> CommandResult | None:
        return await self._request("GET", f"{owner}/upload-result", key)

    async def upload(self, owner: int, key: str, data: bytes) -> CommandResult:
        result = await self._request("PUT", str(owner), key, data)
        if result is None:
            raise ApplicationUnavailable("Приложение не подтвердило загрузку.")
        return result

    async def delete(self, owner: int, key: str, media_id: UUID) -> CommandResult:
        result = await self._request("DELETE", f"{owner}/{media_id}", key)
        if result is None:
            raise ApplicationUnavailable("Приложение не подтвердило удаление.")
        return result

    async def _request(
        self, method: str, path: str, key: str, data: bytes | None = None,
    ) -> CommandResult | None:
        headers = {**self.headers, "Idempotency-Key": key}
        if data is not None:
            headers["Content-Type"] = "video/mp4"
        try:
            async with self.http.request(
                method, f"{self.origin}/internal/tree/ornaments/{path}",
                data=data, headers=headers, allow_redirects=False, timeout=ClientTimeout(total=105),
            ) as response:
                if response.status == 204 and method == "GET":
                    return None
                if response.status == 413:
                    raise OrnamentRejected("Кружок слишком большой. Запишите видео покороче.")
                if response.status in (415, 422):
                    raise OrnamentRejected("Не получилось прочитать этот кружок. Запишите и отправьте новый.")
                if response.status == 409:
                    payload = await response.json()
                    if isinstance(payload, dict) and payload.get("detail") == "idempotency_key_conflict":
                        raise OrnamentRejected("Эта команда уже использована. Попробуйте ещё раз.")
                    return CommandResult.model_validate(payload)
                response.raise_for_status()
                return CommandResult.model_validate_json(await response.read())
        except OrnamentRejected:
            raise
        except (ClientError, asyncio.TimeoutError, ValueError):
            raise ApplicationUnavailable("Не удалось выполнить команду на ёлке.") from None
