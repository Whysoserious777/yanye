from uuid import UUID

from fastapi import APIRouter

from app.common.dependencies import Db, User
from app.common.pagination import Pagination
from app.modules.project.schema import ProjectData

from . import service

router = APIRouter(tags=["课题管理"])


@router.post("/projects", status_code=201, summary="新建课题")
def create_project(data: ProjectData, user: User, db: Db):
    return service.create_project(data, user, db)


@router.get("/projects", summary="查询课题列表")
def projects(user: User, db: Db, page: Pagination):
    return service.projects(user, db, page)


@router.put("/projects/{project_id}/papers/{paper_id}", summary="关联已有论文")
def link(project_id: UUID, paper_id: UUID, user: User, db: Db):
    return service.link(project_id, paper_id, user, db)


@router.get("/projects/{project_id}/papers", summary="查询课题论文")
def project_papers(project_id: UUID, user: User, db: Db, page: Pagination):
    return service.project_papers(project_id, user, db, page)
