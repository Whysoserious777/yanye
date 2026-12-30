import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .search import MCP_ERRORS, TOOLS, Search, collect

PORT = int(os.getenv("SEARCH_AGENT_PORT", "8100"))
MCP_ROOT = Path(__file__).resolve().parents[2] / "search_mcp"


@asynccontextmanager
async def open_mcp():
    python = (
        MCP_ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    env = {
        key: os.environ[key]
        for key in ("SEARCH_MCP_FIXTURE", "OPENALEX_API_KEY")
        if key in os.environ
    }
    parameters = StdioServerParameters(
        command=str(python),
        args=["-X", "utf8", "-m", "mcp_server"],
        cwd=MCP_ROOT,
        env=env,
    )
    async with stdio_client(parameters) as streams, ClientSession(*streams) as session:
        async with asyncio.timeout(20):
            await session.initialize()
            tools = await session.list_tools()
        if not set(TOOLS.values()).issubset({tool.name for tool in tools.tools}):
            raise RuntimeError("缺少预置检索工具")
        yield session


@asynccontextmanager
async def lifespan(application):
    async with open_mcp() as session:
        application.state.session = session
        yield


class Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    jsonrpc: Literal["2.0"]
    id: str | int
    method: str
    params: dict


class DataPart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["data"]
    data: Search


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["message"]
    role: Literal["user"]
    messageId: str = Field(min_length=1, max_length=128)
    parts: list[DataPart] = Field(min_length=1, max_length=1)


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Message


app = FastAPI(lifespan=lifespan, openapi_url=None)


@app.get("/.well-known/agent-card.json")
async def card():
    return {
        "protocolVersion": "0.3.0",
        "name": "研页论文检索",
        "version": "0.1.0",
        "description": "聚合 OpenAlex 和 arXiv 题录与公开链接",
        "url": f"http://{os.getenv('SEARCH_AGENT_HOST', '127.0.0.1')}:{PORT}/",
        "preferredTransport": "JSONRPC",
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["application/json"],
        "defaultOutputModes": ["application/json"],
        "skills": [
            {
                "id": "search",
                "name": "论文检索",
                "description": "通过结构化检索条件并行查询并合并多来源题录",
                "tags": ["openalex", "arxiv"],
            }
        ],
    }


@app.get("/health")
async def health(request: Request):
    try:
        async with asyncio.timeout(2):
            await request.app.state.session.send_ping()
        return {"status": "ok"}
    except (*MCP_ERRORS, TimeoutError):
        return JSONResponse({"status": "unavailable"}, status_code=503)


@app.post("/")
async def send(request: Request):
    def error(code, message, rpc_id=None):
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "error": {"code": code, "message": message},
        }

    # 只接受主应用发出的结构化消息，不允许浏览器跨站直调。
    if (
        "origin" in request.headers
        or request.headers.get("content-type", "").split(";")[0] != "application/json"
    ):
        return error(-32600, "仅支持服务间 JSON 请求")
    try:
        body = await request.json()
    except (ValueError, RecursionError):
        return error(-32700, "JSON 格式无效")
    try:
        rpc = Envelope.model_validate(body)
    except ValidationError:
        return error(-32600, "请求无效")
    if rpc.method != "message/send":
        return error(-32601, "方法不存在", rpc.id)
    try:
        search = Params.model_validate(rpc.params).message.parts[0].data
    except ValidationError:
        return error(-32602, "检索参数无效", rpc.id)
    result = await collect(request.app.state.session, search)
    return {
        "jsonrpc": "2.0",
        "id": rpc.id,
        "result": {
            "kind": "message",
            "role": "agent",
            "messageId": str(uuid4()),
            "parts": [{"kind": "data", "data": result}],
        },
    }
