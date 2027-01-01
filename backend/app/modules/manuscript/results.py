"""只提取被明确选中的第四阶段成果，不携带任务上下文。"""

from app.core.exceptions import fail
from app.infrastructure.database.repository import owned
from app.modules.project.model import Project
from app.modules.research.repository import history


def options(db, user, project):
    owned(db, user, Project, project)
    items = []
    for job in history(db, user, str(project)):
        data = job.research or {}
        if job.state not in ("succeeded", "partial_success"):
            continue
        if (
            job.kind == "compare"
            and data.get("summary")
            and not data.get("summary_error")
        ):
            items.append(
                {
                    "id": job.id,
                    "role": "comparison",
                    "label": "对比结论 · " + data["question"],
                    "text": "\n".join(s["text"] for s in data["summary"]),
                }
            )
            for idea in data.get("ideas", []):
                items.append(
                    {
                        "id": idea["id"],
                        "role": "direction",
                        "label": "待验证假设 · " + idea["hypothesis"],
                        "text": "\n".join(
                            idea[k]
                            for k in (
                                "hypothesis",
                                "difference",
                                "experiment",
                                "metrics",
                                "risk",
                            )
                        ),
                    }
                )
        if job.kind == "refine" and data.get("choice"):
            revised = data["choice"] == "revision"
            text = data["revision" if revised else "proposal"]
            items.append(
                {
                    "id": job.id,
                    "role": "direction",
                    "label": ("已采用修订方案 · " if revised else "已采用原方案 · ")
                    + text[:80],
                    "text": text,
                }
            )
    return items


def selected(db, user, project, ids):
    if not ids:
        return []
    available = {item["id"]: item for item in options(db, user, project)}
    if len(set(ids)) != len(ids) or not set(ids) <= available.keys():
        fail(422, "INVALID_RESEARCH", "请选择当前课题中可用的研究成果")
    items = [available[k] for k in ids]
    if sum(item["role"] == "direction" for item in items) > 1:
        fail(422, "MULTIPLE_DIRECTIONS", "每篇文稿只能选择一个研究方向，请重新保存设置")
    return items
