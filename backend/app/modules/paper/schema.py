from pydantic import BaseModel, ConfigDict, Field, field_validator


class Metadata(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str | None = Field(None, min_length=1, max_length=500)
    authors: str = Field("", max_length=5000)
    year: int | None = Field(None, ge=1, le=9999)
    doi: str | None = Field(None, max_length=300)
    venue: str = Field("", max_length=500)
    abstract: str = Field("", max_length=20000)
    source: str | None = Field(None, max_length=80)
    source_id: str | None = Field(None, max_length=300)

    @field_validator("doi", "source")
    @classmethod
    def normalize(cls, value, info):
        value = (value or "").lower()
        if info.field_name == "doi":
            for prefix in (
                "https://doi.org/",
                "https://dx.doi.org/",
                "http://doi.org/",
                "doi:",
            ):
                value = value.removeprefix(prefix).strip()
        return value or None


def paper_fields(paper, version, size, state, links):
    return {
        "id": paper.id,
        "title": paper.title,
        "authors": paper.authors,
        "year": paper.year,
        "doi": paper.doi,
        "abstract": paper.abstract or "",
        "links": paper.links or [],
        "can_fetch": bool(paper.open_pdf_url and not version),
        "current_version_id": version.id if version else None,
        "parse_state": state or "idle",
        "venue": paper.venue or "",
        "size_bytes": size,
        "project_ids": list(links),
        "created_at": paper.created_at,
        "updated_at": paper.updated_at,
    }
