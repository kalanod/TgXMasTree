from typing import Literal

from pydantic import BaseModel


class ReadyStatus(BaseModel):
    status: Literal["ready"] = "ready"
