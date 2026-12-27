from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.search.schema import Hit

Role = Literal["controller", "search", "reader", "innovation", "writing", "translation"]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    main_profile_id: UUID | None = None
    bindings: dict[Role, UUID] = {}
    fee_mode: Literal["default", "custom", "off"] = "default"
    threshold: int = Field(50000, ge=1, le=1000000000)


class ProfileData(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    provider: Literal["openai", "deepseek", "qwen", "custom"]
    base_url: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=160)


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)


class Edit(ProfileData, Version):
    pass


class Operation(Version):
    kind: Literal["expand", "screen"]
    query: str = Field(min_length=1, max_length=1000)
    items: list[Hit] = Field(default=[], max_length=50)
    profile_id: UUID
    preview_id: UUID | None = None
    confirmed: bool = False


class Rating(BaseModel):
    index: int
    relevance: str = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=1, max_length=1000)
