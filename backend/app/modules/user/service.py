from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import fail
from app.infrastructure.database.repository import add
from app.modules.user.model import Account

from . import repository
from .schema import Profile, profile


def register_account(db, username, password_hash):
    user = Account(username=username, nickname=username, password_hash=password_hash)
    try:
        return add(db, user)
    except IntegrityError:
        db.rollback()
        fail(409, "USERNAME_TAKEN", "用户名已被占用")


def find_active(db, account_id):
    user = repository.by_id(db, account_id)
    if not user or user.status != "active":
        fail(401, "UNAUTHORIZED", "请重新登录")
    return user


def find_by_name(db, username):
    return repository.by_name(db, username)


def me(user: Account):
    return profile(user)


def update(data: Profile, user: Account, db: Session):
    user.nickname = data.nickname
    db.commit()
    return profile(user)


def lock_owner(db, owner_id):
    return repository.lock_owner(db, owner_id)
