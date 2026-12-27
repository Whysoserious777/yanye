from sqlalchemy import select

from app.modules.paper.model import CurrentVersion, Paper, PaperVersion
from app.modules.storage.model import FileObject


def by_digest(db, user, fingerprint):
    return db.scalar(
        select(FileObject).where(
            FileObject.owner_id == user.id, FileObject.digest == fingerprint
        )
    )


def list_files(db, user, page, view):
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
    return page.fetch(db, stmt, view)
