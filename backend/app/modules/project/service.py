from uuid import UUID

from sqlalchemy.orm import Session

from app.infrastructure.database.repository import add, owned
from app.modules.paper import service as papers_service
from app.modules.project.model import Project, ProjectPaper
from app.modules.project.schema import ProjectData
from app.modules.user.model import Account
from app.modules.user.service import lock_owner

from . import repository
from .schema import project_view


def create_project(data: ProjectData, user: Account, db: Session):
    project = Project(owner_id=user.id, **data.model_dump())
    add(db, project)
    db.commit()
    return project_view(project, 0)


def projects(user, db, page):
    return repository.list_projects(db, user, page)


def project_papers(project_id, user, db, page):
    project = owned(db, user, Project, project_id)
    return papers_service.list_papers(db, user, page, project)


def link(project_id: UUID, paper_id: UUID, user: Account, db: Session):
    lock_owner(db, user.id)
    project = owned(db, user, Project, project_id)
    paper = papers_service.require_paper(db, user, paper_id)
    existing = repository.find_link(db, project, paper)
    if not existing:
        add(
            db, ProjectPaper(owner_id=user.id, project_id=project.id, paper_id=paper.id)
        )
        db.commit()
    return {"project_id": project.id, "paper_id": paper.id}
