import sqlalchemy as sa

from app.infrastructure.database.base import now
from app.modules.project.model import ProjectPaper
from app.modules.task.model import Job


def linked(db, user, project, paper):
    return db.scalar(
        sa.select(ProjectPaper.id).where(
            ProjectPaper.owner_id == user.id,
            ProjectPaper.project_id == project,
            ProjectPaper.paper_id == paper,
        )
    )


def history(db, user, project):
    return db.scalars(
        sa.select(Job)
        .where(Job.owner_id == user.id, Job.project_id == project, Job.kind != "write")
        .order_by(Job.created_at.desc())
    ).all()


def current(db, jid):
    return db.scalar(
        sa.select(Job)
        .where(Job.id == jid)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def recover(db):
    for job in db.scalars(
        sa.select(Job)
        .where(
            Job.kind.in_(["compare", "refine"]),
            Job.state == "running",
            Job.lease_until <= now(),
        )
        .with_for_update(skip_locked=True)
    ):
        job.state = "failed"
        job.error_code = "INTERRUPTED"
        if (
            job.kind == "compare"
            and sum("cells" in p for p in job.research["papers"]) >= 2
        ):
            job.research = dict(job.research, summary_error=True)
        job.unread = True
        job.lease_until = None
