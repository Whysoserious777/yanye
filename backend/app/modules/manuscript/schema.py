from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class MapSelection(Input):
    papers: list[UUID] = Field(min_length=1, max_length=200)


class ResearchPlan(Input):
    background: str = Field(default="", max_length=600, pattern=r"^[^\x00]*$")
    baseline: str = Field(default="", max_length=600, pattern=r"^[^\x00]*$")
    gap: str = Field(default="", max_length=600, pattern=r"^[^\x00]*$")
    contribution: str = Field(default="", max_length=600, pattern=r"^[^\x00]*$")
    approach: str = Field(default="", max_length=600, pattern=r"^[^\x00]*$")
    feasibility: str = Field(default="", max_length=600, pattern=r"^[^\x00]*$")
    validation: str = Field(default="", max_length=600, pattern=r"^[^\x00]*$")


class Draft(Input):
    research_plans: dict[Literal["empirical", "review"], ResearchPlan] = Field(
        default_factory=dict
    )
    requirements: str = Field(default="", max_length=2000, pattern=r"^[^\x00]*$")
    custom_direction: str = Field(default="", max_length=3000, pattern=r"^[^\x00]*$")
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["empirical", "review"]
    language: Literal["zh", "en"]
    citation_style: Literal["gbt7714", "ieee"] = "gbt7714"
    materials: list[UUID] = Field(default_factory=list, max_length=100)
    papers: list[UUID] = Field(default_factory=list, max_length=200)
    research: list[UUID] = Field(default_factory=list, max_length=20)


class Chapter(Input):
    title: str = Field(min_length=1, max_length=150, pattern=r"^[^\r\n\x00]+$")
    focus: str = Field(min_length=1, max_length=600, pattern=r"^[^\x00]+$")


class Outline(Input):
    chapters: list[Chapter] = Field(min_length=2, max_length=20)


class Generate(Input):
    preview_id: UUID
    confirmed: Literal[True]


class Question(Input):
    message: str = Field(min_length=1, max_length=4000, pattern=r"^[^\x00]+$")
    mode: Literal["auto", "casual", "direction", "outline", "body"] = "auto"
    thread: UUID | None = None
    chapter: int | None = Field(default=None, ge=1, le=20)


class Send(Question, Generate):
    evidence_keys: list[str] = Field(default_factory=list, max_length=12)


class RenameDiscussion(Input):
    title: str = Field(min_length=1, max_length=100)
    revision: int = Field(ge=1)


MaterialRole = Literal["note", "idea", "experiment"]


class Notes(Input):
    role: MaterialRole | None = None
    revision: int
    text: str = Field(default="", max_length=100000)
    caption: str = Field(default="", max_length=300)
    sheet: str = Field(default="", max_length=255)
    header: int = Field(default=1, ge=1)
    column: int = Field(default=1, ge=1)
    metric: str = Field(default="", max_length=100)
    unit: str = Field(default="", max_length=50)


class Approval(Input):
    revision: int
    consent: Literal[True]


class Parse(Input):
    revision: int
    mode: Literal["local", "mineru"]
    approval_id: UUID | None = None
