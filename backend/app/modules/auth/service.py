import hashlib
from datetime import timedelta
from time import time

import jwt
from sqlalchemy.orm import Session

from app.core.config import JWT_KEY
from app.core.exceptions import BusinessError, fail
from app.core.security import matches, passwords
from app.infrastructure.database.base import now
from app.infrastructure.database.repository import add
from app.modules.auth.model import LoginSession
from app.modules.auth.schema import ChangePassword, Credentials, Register
from app.modules.user import service as users
from app.modules.user.model import Account

from . import repository


def issue(db, user):
    login_session = LoginSession(
        owner_id=user.id, expires_at=now() + timedelta(hours=24)
    )
    add(db, login_session)
    db.commit()
    token = jwt.encode(
        {"sub": user.id, "sid": login_session.id, "exp": login_session.expires_at},
        JWT_KEY,
        algorithm="HS256",
    )
    return {"access_token": token, "token_type": "bearer", "user": users.me(user)}


def authenticate(db, token):
    error = BusinessError(401, "UNAUTHORIZED", "请重新登录")
    if not token:
        raise error
    try:
        payload = jwt.decode(
            token,
            JWT_KEY,
            algorithms=["HS256"],
            options={"require": ["sub", "sid", "exp"]},
        )
    except jwt.InvalidTokenError:
        raise error from None
    login_session = repository.active_session(db, payload)
    if not login_session:
        raise error
    return users.find_active(db, login_session.owner_id), login_session


def register(data: Register, db: Session):
    if data.password != data.confirm_password:
        fail(422, "PASSWORD_MISMATCH", "两次输入的密码不一致")
    user = users.register_account(db, data.username, passwords.hash(data.password))
    return issue(db, user)


def throttle(db, key, limit):
    # 先原子登记，再验证密码，避免并发请求绕过次数限制。
    key = hashlib.sha256(key.encode()).hexdigest()
    stamp = int(time())
    row = repository.lock_throttle(db, key, stamp)
    if stamp - row.window_start >= 900:
        row.window_start = stamp
        row.attempts = 0
    if row.attempts >= limit:
        fail(429, "LOGIN_THROTTLED", "登录失败次数过多，请稍后重试")
    row.attempts += 1
    return row


def login(data: Credentials, client_ip, db: Session):
    ip = throttle(db, "ip:" + client_ip, 50)
    username = throttle(db, "name:" + data.username, 5)
    user = users.find_by_name(db, data.username)
    if not matches(user, data.password) or not user or user.status != "active":
        db.commit()
        fail(401, "INVALID_CREDENTIALS", "用户名或密码错误，或账号不可用")
    username.attempts = 0
    ip.attempts -= 1
    return issue(db, user)


def logout(login_session, db: Session):
    login_session.revoked_at = now()
    db.commit()
    return {"ok": True}


def password_change(data: ChangePassword, user: Account, db: Session, login_session):
    if data.new_password != data.confirm_password:
        fail(422, "PASSWORD_MISMATCH", "两次输入的密码不一致")
    attempts = throttle(db, "change:" + user.id, 5)
    if not matches(user, data.old_password):
        db.commit()
        fail(403, "PASSWORD_INVALID", "原密码不正确")
    attempts.attempts = 0
    user.password_hash = passwords.hash(data.new_password)
    repository.revoke_others(db, user, login_session)
    db.commit()
    return {"ok": True}
