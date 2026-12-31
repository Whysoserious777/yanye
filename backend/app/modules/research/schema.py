from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class RequestData(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal[
        "compare",
        "ideas",
        "refine",
        "papers",
        "summary",
        "resume",
        "critique",
        "revision",
    ]

    @property
    def search_only(self):
        return self.kind in ("refine", "resume")

    project_id: UUID
    source: UUID | None = None
    idea_id: UUID | None = None
    versions: list[UUID] = Field(default_factory=list, max_length=20)
    dimensions: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(
        default_factory=list, max_length=12
    )
    question: str = Field(default="", max_length=500)
    conditions: str = Field(default="", max_length=1000)
    proposal: str = Field(default="", max_length=3000)
    query: str = Field(default="", max_length=240)
    preview_id: UUID | None = None
    confirmed: StrictBool = False
    approve: StrictBool = False
    confirm_risk: StrictBool = False


class Choice(BaseModel):
    version: Literal["original", "revision"]


class Candidate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    hypothesis: str = Field(min_length=1, max_length=500)
    difference: str = Field(min_length=1, max_length=500)
    experiment: str = Field(min_length=1, max_length=500)
    metrics: str = Field(min_length=1, max_length=300)
    risk: str = Field(min_length=1, max_length=300)
    query: str = Field(min_length=1, max_length=240)
    refs: list[int] = Field(min_length=1, max_length=12)
