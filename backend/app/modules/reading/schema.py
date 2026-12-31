from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.llm.schema import Version


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=2, max_length=8000)
    page_no: int | None = Field(default=None, ge=1, le=100000)


class SummaryRequest(Version):
    model_config = ConfigDict(extra="forbid")
    profile_id: UUID
    language: Literal["zh", "en"] = "zh"
    approve_parse: bool = Field(default=False, strict=True)
    remember_parse: bool = Field(default=False, strict=True)
    confirm_risk: bool = Field(default=False, strict=True)


class Resume(Version):
    model_config = ConfigDict(extra="forbid")
    profile_id: UUID


class AskRequest(Version):
    model_config = ConfigDict(extra="forbid")
    profile_id: UUID
    mode: Literal["selection", "fulltext", "retrieval"] = "selection"
    question: str = Field(min_length=1, max_length=1000)
    language: Literal["zh", "en"] = "zh"
    selection: Selection | None = None
    save_history: bool = False
    conversation_id: UUID | None = None


class ConversationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str | None = Field(default=None, min_length=1, max_length=80)
    archived: bool | None = None
