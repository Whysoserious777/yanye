from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.common.dependencies import Db, User
from app.core.exceptions import fail
from app.modules.llm.schema import (
    Edit,
    Endpoint,
    Operation,
    ProfileData,
    Rename,
    Role,
    Settings,
    Version,
)

from . import service

router = APIRouter(tags=["模型与费用"])


def credential(request):
    value = request.headers.get("X-Model-Key", "")
    if (
        not value
        or not value.isascii()
        or not value.isprintable()
        or " " in value
        or len(value) > 4096
    ):
        fail(422, "MODEL_LOCKED", "请先填写有效的 API Key")
    return value


@router.post("/models/discover", summary="连接服务商并读取模型列表")
def discover(data: Endpoint, user: User, request: Request):
    return service.discover(data, credential(request))


@router.get("/models", summary="查看模型配置")
def models(user: User, db: Db):
    return service.models(user, db)


@router.put("/models/settings", summary="保存模型偏好")
def configure(settings: Settings, user: User, db: Db):
    return service.configure(settings, user, db)


@router.put("/agent-bindings/{role}", summary="设置角色模型")
def bind(role: Role, data: dict[str, UUID | None], user: User, db: Db):
    return service.bind(role, data, user, db)


@router.post("/models", status_code=201, summary="新建模型配置")
def create(data: ProfileData, user: User, db: Db, request: Request):
    key = credential(request) if "X-Model-Key" in request.headers else None
    return service.create(data, user, db, key)


@router.patch("/models/{pid}/name", summary="修改配置名称")
def rename(pid: UUID, data: Rename, user: User, db: Db):
    return service.rename(pid, data, user, db)


@router.patch("/models/{pid}", summary="修改模型配置")
def edit(pid: UUID, data: Edit, user: User, db: Db, request: Request):
    key = credential(request) if "X-Model-Key" in request.headers else None
    return service.edit(pid, data, user, db, key)


@router.delete("/models/{pid}", summary="删除未使用的模型配置")
def remove(pid: UUID, user: User, db: Db, revision: int = Query(ge=1)):
    return service.remove(pid, revision, user, db)


@router.post("/models/{pid}/test", summary="测试模型连接")
def test_connection(pid: UUID, data: Version, user: User, db: Db, request: Request):
    return service.test_connection(pid, data, user, db, credential(request))


@router.post("/search/preview", summary="预估检索调用用量")
def preview(data: Operation, user: User, db: Db):
    return service.preview(data, user, db)


@router.post("/search/{kind}", summary="执行智能扩词或筛选")
def execute(
    kind: Literal["expand", "screen"],
    data: Operation,
    user: User,
    db: Db,
    request: Request,
):
    return service.execute(kind, data, user, db, credential(request))
