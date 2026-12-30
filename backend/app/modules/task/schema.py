from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["mock"]
    scenario: Literal["success", "confirm", "fail", "unknown"] = "success"


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt: int = Field(ge=0)
    confirm_risk: bool = Field(default=False, strict=True)
