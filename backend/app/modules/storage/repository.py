from sqlalchemy import select

from app.infrastructure.database.base import now
from app.modules.manuscript.model import Material
from app.modules.paper.model import CurrentVersion, Paper, PaperVersion
from app.modules.storage.model import FileObject, PendingRemoval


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
    first_material = (
        select(Material.id)
        .where(Material.file_id == FileObject.id)
        .order_by(Material.created_at, Material.id)
        .limit(1)
        .correlate(FileObject)
        .scalar_subquery()
    )
    stmt = (
        select(
            FileObject,
            PaperVersion,
            Paper.title,
            CurrentVersion.version_id,
            Material.id,
            Material.name,
            Material.project_id,
        )
        .select_from(FileObject)
        .outerjoin(PaperVersion, PaperVersion.id == first_version)
        .outerjoin(Paper, Paper.id == PaperVersion.paper_id)
        .outerjoin(CurrentVersion, CurrentVersion.paper_id == Paper.id)
        .outerjoin(Material, Material.id == first_material)
        .where(FileObject.owner_id == user.id)
        .order_by(FileObject.created_at.desc(), FileObject.id)
    )
    return page.fetch(db, stmt, view)


def release_unused(db, owner, ids):
    # 同账号的其他题录可能仍引用这一份原件。
    rows = db.scalars(
        select(FileObject).where(
            FileObject.owner_id == owner.id,
            FileObject.id.in_(ids),
            ~select(Material.id).where(Material.file_id == FileObject.id).exists(),
            ~select(PaperVersion.id)
            .where(PaperVersion.file_id == FileObject.id)
            .exists(),
        )
    ).all()
    for file in rows:
        owner.used_bytes -= file.size_bytes
        db.add(
            PendingRemoval(
                storage_key=file.storage_key, owner_id=owner.id, retry_at=now()
            )
        )
        db.delete(file)
    return [file.storage_key for file in rows]


def pending(db, keys):
    stmt = select(PendingRemoval)
    if keys is None:
        stmt = (
            stmt.where(PendingRemoval.retry_at <= now())
            .order_by(PendingRemoval.retry_at)
            .limit(10)
        )
    else:
        stmt = stmt.where(PendingRemoval.storage_key.in_(keys))
    return db.scalars(stmt.with_for_update(skip_locked=True)).all()


def finish_removal(db, item):
    db.delete(item)
