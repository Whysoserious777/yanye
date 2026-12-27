from sqlalchemy import func, select

from app.modules.project.model import Project, ProjectPaper

from .schema import project_view


def list_projects(db, user, page):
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


def find_link(db, project, paper):
    return db.scalar(
        select(ProjectPaper).where(
            ProjectPaper.project_id == project.id, ProjectPaper.paper_id == paper.id
        )
    )
