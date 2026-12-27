import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.user.model import Account


def lock_owner(db: Session, owner_id: str):
    # SQLite 不支持行锁，先发一条无副作用的更新以串行化本地写入。
    if db.get_bind().dialect.name == "sqlite":
        db.execute(
            sa.update(Account)
            .where(Account.id == owner_id)
            .values(used_bytes=Account.used_bytes)
        )
    return db.scalar(
        sa.select(Account)
        .where(Account.id == owner_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def by_name(db, username):
    return db.scalar(select(Account).where(Account.username == username))


def by_id(db, account_id):
    return db.get(Account, account_id)
