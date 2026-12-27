import logging
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.config import FILE_LIMIT
from app.core.exceptions import BusinessError
from app.infrastructure.database.session import check_database
from app.router import router

app = FastAPI(title="智能论文辅助系统", version="0.2.0")
app.include_router(router)


@app.exception_handler(BusinessError)
async def business_error(request, exc):
    return error(exc.status, exc.code, exc.message)


def error(status, code, message, details=None):
    return JSONResponse(
        status_code=status,
        content={
            "code": code,
            "message": message,
            "details": details or {},
            "request_id": str(uuid4()),
        },
    )


@app.middleware("http")
async def protect(request: Request, call_next):
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > FILE_LIMIT + 1_000_000:
        return error(413, "FILE_TOO_LARGE", "请求超过文件大小上限")
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    if isinstance(exc.detail, dict):
        return error(exc.status_code, **exc.detail)
    return error(exc.status_code, "HTTP_ERROR", "资源不存在或请求无效")


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    fields = [str(i["loc"][-1]) for i in exc.errors() if i["loc"]]
    message = (
        "密码长度应为 15 至 64 个字符"
        if any("password" in f for f in fields)
        else "请检查输入参数"
    )
    return error(422, "VALIDATION_ERROR", message, {"fields": fields})


@app.exception_handler(Exception)
async def internal_error(request, exc):
    response = error(500, "INTERNAL_ERROR", "服务暂不可用")
    logging.getLogger(__name__).error("请求异常类型 %s", type(exc).__name__)
    return response


@app.get("/api/v1/health", tags=["系统"], summary="检查服务与数据库")
@app.get("/health", tags=["系统"], summary="检查服务与数据库")
def health():
    check_database()
    return {"status": "ok"}
