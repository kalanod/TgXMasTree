from pydantic import BaseModel, ConfigDict, PositiveInt


class BotRuntimeConfiguration(BaseModel):
    model_config = ConfigDict(strict=True)

    revision: PositiveInt
    telegram_id: PositiveInt
    token: str
    public_url: str
