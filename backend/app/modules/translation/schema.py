from uuid import UUID

from pydantic import Field

from app.modules.llm.schema import Version


class RequestRange(Version):
    first: int = Field(ge=1)
    last: int = Field(ge=1)
    profile_id: UUID
    context_limit: int = Field(default=65536, ge=8192, le=2000000)
    output_limit: int = Field(default=32768, ge=4096, le=65536)


class Submit(RequestRange):
    preview_id: UUID
    confirmed: bool = Field(default=False, strict=True)
