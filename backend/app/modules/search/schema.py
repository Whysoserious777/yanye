import hmac
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import JWT_KEY
from app.core.exceptions import fail

Source = Literal["openalex", "arxiv"]


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=1000)
    sources: list[Source] = Field(
        default=["openalex", "arxiv"], min_length=1, max_length=2
    )
    year_range: tuple[int | None, int | None] | None = None
    language: Literal["all", "zh", "en"] = "all"
    limit: int = Field(20, ge=1, le=50)

    @model_validator(mode="after")
    def check_range(self):
        lo, hi = self.year_range or (None, None)
        if not 1 <= (lo if lo is not None else 1) <= (
            hi if hi is not None else 9999
        ) <= 9999 or len(set(self.sources)) != len(self.sources):
            raise ValueError
        return self


class Hit(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    authors: list[str] = Field(default=[], max_length=5000)
    year: int | None = None
    source: Source
    source_id: str = Field(min_length=1, max_length=300)
    doi: str | None = None
    abstract: str | None = None
    landing_url: str | None = None
    open_pdf_url: str | None = None
    language: str | None = None
    possible_duplicate: bool = False
    citation_count: int | None = None
    links: list[str] = []
    ticket: str = ""

    def signature(self, owner):
        payload = json.dumps(self.model_dump(exclude={"ticket"}), sort_keys=True)
        return hmac.new(
            JWT_KEY.encode(), ("hit:" + owner + ":" + payload).encode(), "sha256"
        ).hexdigest()

    def verify(self, owner):
        if not hmac.compare_digest(
            self.ticket.encode(), self.signature(owner).encode()
        ):
            fail(409, "INVALID_RESULT", "请重新检索后再操作")
