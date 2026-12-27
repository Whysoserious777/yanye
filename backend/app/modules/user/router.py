from fastapi import APIRouter

from app.common.dependencies import Db, User
from app.modules.user.schema import Profile

from . import service

router = APIRouter(tags=["用户管理"])


@router.get("/me", summary="查看个人信息")
def me(user: User):
    return service.me(user)


@router.patch("/me", summary="修改昵称")
def update(data: Profile, user: User, db: Db):
    return service.update(data, user, db)
