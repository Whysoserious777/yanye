from sqlalchemy import select

from app.core.exceptions import fail


def owned(db, user, model, resource_id):
    result = db.scalar(
        select(model).where(model.owner_id == user.id, model.id == str(resource_id))
    )
    if not result:
        fail(404, "NOT_FOUND", "资源不存在")
    return result


def add(db, record):
    db.add(record)
    db.flush()
    return record
