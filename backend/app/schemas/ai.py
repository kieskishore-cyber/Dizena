
from typing import Literal
from pydantic import BaseModel, Field


class AIConnectionCheck(BaseModel):
    status: Literal["connected"]
    message: str = Field(min_length=1)
    service: str = "DIZENA AI"
