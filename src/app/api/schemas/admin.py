from pydantic import BaseModel, ConfigDict, SecretStr, StrictBool


class AdminClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    secret: SecretStr


class ModerationChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: StrictBool
