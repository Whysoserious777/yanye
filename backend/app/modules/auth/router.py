from fastapi import APIRouter, Request

from app.common.dependencies import Db, User
from app.modules.auth.schema import ChangePassword, Credentials, Register

from . import service

router = APIRouter(tags=["用户认证"])


@router.post("/auth/register", status_code=201, summary="注册账号")
def register(data: Register, db: Db):
    return service.register(data, db)


@router.post("/auth/login", summary="登录")
def login(data: Credentials, request: Request, db: Db):
    return service.login(data, request.client.host if request.client else "-", db)


@router.post("/auth/logout", summary="退出登录")
def logout(request: Request, db: Db, user: User):
    return service.logout(request.state.login_session, db)


@router.post("/me/password", summary="修改密码")
def password_change(data: ChangePassword, user: User, db: Db, request: Request):
    return service.password_change(data, user, db, request.state.login_session)
