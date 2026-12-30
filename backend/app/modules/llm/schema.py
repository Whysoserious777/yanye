from typing import Literal
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from app.modules.search.schema import Hit

Role = Literal["controller", "search", "reader", "innovation", "writing", "translation"]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    main_profile_id: UUID | None = None
    bindings: dict[Role, UUID] = {}
    fee_mode: Literal["default", "custom", "off"] = "default"
    threshold: int = Field(50000, ge=1, le=1000000000)


class Endpoint(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    provider: Literal["openai", "deepseek", "qwen", "custom"]
    base_url: str = Field(min_length=1, max_length=500)


class ProfileData(Endpoint):
    name: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=160)


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)


class Rename(Version):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    previous_name: str = Field(min_length=1, max_length=80)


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


class ReadingAnswer(BaseModel):
    """单篇总结与选段问答的模型返回结构。"""

    model_config = ConfigDict(extra="ignore")
    answer: str = Field(
        min_length=1,
        max_length=30000,
        validation_alias=AliasChoices("answer", "summary"),
    )
    used: list[int] = Field(default_factory=list, max_length=1000)
    sufficient: bool = True
