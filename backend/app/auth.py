import hashlib
from datetime import timedelta
from time import time
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import JWT_KEY, STORAGE_LIMIT
from .db import Account, LoginSession, Throttle, now, session

router = APIRouter()
Db = Annotated[Session, Depends(session)]
bearer = HTTPBearer(auto_error=False)
passwords = PasswordHasher()
placeholder = passwords.hash("未注册账号也执行相同验证")
Password = Annotated[str, Field(min_length=15, max_length=64)]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: Name
    password: Password


class Register(Credentials):
    confirm_password: Password


class ChangePassword(BaseModel):
    old_password: Password
    new_password: Password
    confirm_password: Password


class Profile(BaseModel):
    nickname: Name


def fail(status, code, message):
    raise HTTPException(status, detail={"code": code, "message": message})


def profile(user):
    return {
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname,
        "role": user.role,
        "used_bytes": user.used_bytes,
        "limit_bytes": STORAGE_LIMIT,
    }


def issue(db, user):
    login_session = LoginSession(
        owner_id=user.id, expires_at=now() + timedelta(hours=24)
    )
    db.add(login_session)
    db.commit()
    token = jwt.encode(
        {"sub": user.id, "sid": login_session.id, "exp": login_session.expires_at},
        JWT_KEY,
        algorithm="HS256",
    )
    return {"access_token": token, "token_type": "bearer", "user": profile(user)}


def current_user(
    request: Request,
    db: Db,
    token: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
):
    error = HTTPException(401, detail={"code": "UNAUTHORIZED", "message": "请重新登录"})
    if not token:
        raise error
    try:
        payload = jwt.decode(
            token.credentials,
            JWT_KEY,
            algorithms=["HS256"],
            options={"require": ["sub", "sid", "exp"]},
        )
    except jwt.InvalidTokenError:
        raise error from None
    login_session = db.scalar(
        select(LoginSession).where(
            LoginSession.id == payload["sid"],
            LoginSession.owner_id == payload["sub"],
            LoginSession.revoked_at.is_(None),
            LoginSession.expires_at > now(),
        )
    )
    if not login_session:
        raise error
    user = db.get(Account, login_session.owner_id)
    if not user or user.status != "active":
        raise error
    request.state.login_session = login_session
    return user


User = Annotated[Account, Depends(current_user)]


@router.post("/auth/register", status_code=201)
def register(data: Register, db: Db):
    if data.password != data.confirm_password:
        fail(422, "PASSWORD_MISMATCH", "两次输入的密码不一致")
    user = Account(
        username=data.username,
        nickname=data.username,
        password_hash=passwords.hash(data.password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        fail(409, "USERNAME_TAKEN", "用户名已被占用")
    return issue(db, user)


def throttle(db, key, limit):
    # 先原子登记，再验证密码，避免并发请求绕过次数限制。
    from sqlalchemy.dialects.postgresql import insert as pg
    from sqlalchemy.dialects.sqlite import insert as sqlite

    insert = sqlite if db.get_bind().dialect.name == "sqlite" else pg
    key = hashlib.sha256(key.encode()).hexdigest()
    stamp = int(time())
    db.execute(
        insert(Throttle)
        .values(key=key, attempts=0, window_start=stamp)
        .on_conflict_do_nothing()
    )
    row = db.scalar(select(Throttle).where(Throttle.key == key).with_for_update())
    if stamp - row.window_start >= 900:
        row.window_start = stamp
        row.attempts = 0
    if row.attempts >= limit:
        fail(429, "LOGIN_THROTTLED", "登录失败次数过多，请稍后重试")
    row.attempts += 1
    return row


def matches(user, password):
    try:
        return passwords.verify(user.password_hash if user else placeholder, password)
    except VerificationError:
        return False


@router.post("/auth/login")
def login(data: Credentials, request: Request, db: Db):
    ip = throttle(db, "ip:" + (request.client.host if request.client else "-"), 50)
    username = throttle(db, "name:" + data.username, 5)
    user = db.scalar(select(Account).where(Account.username == data.username))
    if not matches(user, data.password) or not user or user.status != "active":
        db.commit()
        fail(401, "INVALID_CREDENTIALS", "用户名或密码错误，或账号不可用")
    username.attempts = 0
    ip.attempts -= 1
    return issue(db, user)


@router.post("/auth/logout")
def logout(request: Request, db: Db, user: User):
    request.state.login_session.revoked_at = now()
    db.commit()
    return {"ok": True}


@router.get("/me")
def me(user: User):
    return profile(user)


@router.patch("/me")
def update(data: Profile, user: User, db: Db):
    user.nickname = data.nickname
    db.commit()
    return profile(user)


@router.post("/me/password")
def password_change(data: ChangePassword, user: User, db: Db, request: Request):
    if data.new_password != data.confirm_password:
        fail(422, "PASSWORD_MISMATCH", "两次输入的密码不一致")
    attempts = throttle(db, "change:" + user.id, 5)
    if not matches(user, data.old_password):
        db.commit()
        fail(403, "PASSWORD_INVALID", "原密码不正确")
    attempts.attempts = 0
    user.password_hash = passwords.hash(data.new_password)
    db.query(LoginSession).filter(
        LoginSession.owner_id == user.id,
        LoginSession.id != request.state.login_session.id,
        LoginSession.revoked_at.is_(None),
    ).update({"revoked_at": now()})
    db.commit()
    return {"ok": True}
