from typing import Annotated

from fastapi import Header, Path


OwnerID = Annotated[int, Path(gt=0, lt=2**63)]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9:_-]{1,160}$")]
