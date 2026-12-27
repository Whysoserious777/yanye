from pydantic import BaseModel, ConfigDict, Field


class ProjectData(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)
    goal: str = Field(default="", max_length=10000)


def project_view(project, count):
    return {
        "id": project.id,
        "title": project.title,
        "goal": project.goal,
        "paper_count": count,
        "created_at": project.created_at,
    }
