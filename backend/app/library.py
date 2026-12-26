from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from .auth import Db, User, fail
from .config import FILE_LIMIT, FILE_ROOT, STORAGE_LIMIT
from .db import (
    CurrentVersion,
    FileObject,
    Paper,
    PaperVersion,
    Project,
    ProjectPaper,
    lock_owner,
)

router = APIRouter()


class ProjectData(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)
    goal: str = Field(default="", max_length=10000)


class Page:
    def __init__(
        self,
        cursor: int = Query(0, ge=0, le=2_000_000_000),
        limit: int = Query(100, ge=1, le=200),
    ):
        self.start = cursor
        self.limit = limit

    def fetch(self, db, stmt, formatter):
        rows = db.execute(stmt.offset(self.start).limit(self.limit + 1)).all()
        return {
            "items": [formatter(*row) for row in rows[: self.limit]],
            "next_cursor": str(self.start + self.limit)
            if len(rows) > self.limit
            else None,
        }


Pagination = Annotated[Page, Depends()]


def owned(db, user, model, resource_id):
    result = db.scalar(
        select(model).where(model.owner_id == user.id, model.id == str(resource_id))
    )
    if not result:
        fail(404, "NOT_FOUND", "资源不存在")
    return result


def project_view(project, count):
    return {
        "id": project.id,
        "title": project.title,
        "goal": project.goal,
        "paper_count": count,
        "created_at": project.created_at,
    }


@router.post("/projects", status_code=201)
def create_project(data: ProjectData, user: User, db: Db):
    project = Project(owner_id=user.id, **data.model_dump())
    db.add(project)
    db.commit()
    return project_view(project, 0)


@router.get("/projects")
def projects(user: User, db: Db, page: Pagination):
    count = (
        select(func.count(ProjectPaper.id))
        .where(ProjectPaper.project_id == Project.id)
        .scalar_subquery()
    )
    return page.fetch(
        db,
        select(Project, count)
        .where(Project.owner_id == user.id)
        .order_by(Project.created_at.desc(), Project.id),
        project_view,
    )


@router.put("/projects/{project_id}/papers/{paper_id}")
def link(project_id: UUID, paper_id: UUID, user: User, db: Db):
    lock_owner(db, user.id)
    project = owned(db, user, Project, project_id)
    paper = owned(db, user, Paper, paper_id)
    existing = db.scalar(
        select(ProjectPaper).where(
            ProjectPaper.project_id == project.id, ProjectPaper.paper_id == paper.id
        )
    )
    if not existing:
        db.add(ProjectPaper(owner_id=user.id, project_id=project.id, paper_id=paper.id))
        db.commit()
    return {"project_id": project.id, "paper_id": paper.id}


def paper_view(db, paper):
    return batch_view(db, [paper])[0]


def batch_view(db, papers):
    # 当页批量加载版本及所属课题，避免跨机器逐行查询。
    if not papers:
        return []
    ids = [paper.id for paper in papers]
    records = db.execute(
        select(PaperVersion, FileObject.size_bytes)
        .join(CurrentVersion, CurrentVersion.version_id == PaperVersion.id)
        .join(FileObject, FileObject.id == PaperVersion.file_id)
        .where(CurrentVersion.paper_id.in_(ids))
    )
    versions = {v.paper_id: (v, size) for v, size in records}
    links = {key: [] for key in ids}
    for pid, project in db.execute(
        select(ProjectPaper.paper_id, ProjectPaper.project_id).where(
            ProjectPaper.paper_id.in_(ids)
        )
    ):
        links[pid].append(project)
    return [
        paper_fields(paper, *versions.get(paper.id, (None, 0)), links[paper.id])
        for paper in papers
    ]


def paper_fields(paper, version, size, links):
    return {
        "id": paper.id,
        "title": paper.title,
        "authors": paper.authors,
        "year": paper.year,
        "doi": paper.doi,
        "current_version_id": version.id if version else None,
        "version_count": version.version_no if version else 0,
        "size_bytes": size,
        "project_ids": list(links),
        "created_at": paper.created_at,
        "updated_at": paper.updated_at,
    }


def list_papers(db, user, page, project=None):
    stmt = (
        select(Paper)
        .where(Paper.owner_id == user.id)
        .order_by(Paper.updated_at.desc(), Paper.id)
    )
    if project:
        stmt = stmt.join(ProjectPaper, ProjectPaper.paper_id == Paper.id).where(
            ProjectPaper.project_id == project.id
        )
    result = page.fetch(db, stmt, lambda paper: paper)
    result["items"] = batch_view(db, result["items"])
    return result


@router.get("/papers")
def papers(user: User, db: Db, page: Pagination):
    return list_papers(db, user, page)


@router.get("/projects/{project_id}/papers")
def project_papers(project_id: UUID, user: User, db: Db, page: Pagination):
    return list_papers(db, user, page, owned(db, user, Project, project_id))


@router.get("/papers/{paper_id}")
def paper_detail(paper_id: UUID, user: User, db: Db):
    return paper_view(db, owned(db, user, Paper, paper_id))


def version_view(version, size):
    return {
        "id": version.id,
        "paper_id": version.paper_id,
        "filename": version.filename,
        "version_no": version.version_no,
        "size_bytes": size,
        "created_at": version.created_at,
    }


@router.get("/papers/{paper_id}/versions")
def versions(paper_id: UUID, user: User, db: Db, page: Pagination):
    paper = owned(db, user, Paper, paper_id)
    stmt = (
        select(PaperVersion, FileObject.size_bytes)
        .join(FileObject, FileObject.id == PaperVersion.file_id)
        .where(PaperVersion.paper_id == paper.id)
        .order_by(PaperVersion.version_no.desc())
    )
    return page.fetch(db, stmt, version_view)


@router.get("/versions/{version_id}/file")
def read_file(version_id: UUID, user: User, db: Db):
    version = owned(db, user, PaperVersion, version_id)
    file = owned(db, user, FileObject, version.file_id)
    path = FILE_ROOT / file.storage_key
    if not path.is_file():
        fail(404, "FILE_UNAVAILABLE", "原文件不可用")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename="paper.pdf",
        content_disposition_type="inline",
    )


@router.get("/me/storage")
def storage(user: User, db: Db, page: Pagination):
    def view(file, record, title, current):
        return {
            **version_view(record, file.size_bytes),
            "file_id": file.id,
            "title": title,
            "is_current": record.id == current,
        }

    # 多份题录共用同一原件时按首次保存的版本展示一次。
    first_version = (
        select(PaperVersion.id)
        .where(PaperVersion.file_id == FileObject.id)
        .order_by(PaperVersion.created_at, PaperVersion.id)
        .limit(1)
        .correlate(FileObject)
        .scalar_subquery()
    )
    stmt = (
        select(FileObject, PaperVersion, Paper.title, CurrentVersion.version_id)
        .select_from(FileObject)
        .join(PaperVersion, PaperVersion.id == first_version)
        .join(Paper, Paper.id == PaperVersion.paper_id)
        .join(CurrentVersion, CurrentVersion.paper_id == Paper.id)
        .where(FileObject.owner_id == user.id)
        .order_by(FileObject.created_at.desc(), FileObject.id)
    )
    return {
        **page.fetch(db, stmt, view),
        "used_bytes": user.used_bytes,
        "limit_bytes": STORAGE_LIMIT,
        "max_file_bytes": FILE_LIMIT,
    }
