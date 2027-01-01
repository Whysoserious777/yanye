# 研页独立检索 Agent

[服务入口](agent/app.py) 接收请求，[检索逻辑](agent/search.py) 负责查询文献来源。

主应用把检索条件提交给独立 Agent。Agent 启动时发现并复用一个只读 MCP 子进程，并行查询 OpenAlex 与 arXiv。无需数据库、用户模型凭据或论文库访问参数。

## 启动

从仓库根目录执行以下 PowerShell 命令。两个项目分别安装依赖。

```powershell
uv sync --project search_mcp --locked --python 3.12
uv sync --project search_agent --locked --python 3.12
Set-Location search_agent
.venv/Scripts/python.exe -m agent
```

默认监听 `127.0.0.1:8100`。如需改端口，将主应用和 Agent 的 `SEARCH_AGENT_PORT` 设成相同的值。此启动方式仅在本机监听。可通过环境变量 `OPENALEX_API_KEY` 设置平台检索凭据。启动前设置 `SEARCH_MCP_FIXTURE=1` 会改用离线虚构题录。模型密钥和用户数据不应放入此进程的环境变量。

## ECS 试运行

Compose 由 `agent` 容器运行 Uvicorn 并启动 MCP。API 通过 `SEARCH_AGENT_HOST=agent` 在 search 网络内访问 8100，宿主机不发布该端口。无需再从 Windows 启动 Agent。检查方式见[部署说明](../deploy/README.md)。

## 协议与边界

实现 [A2A 0.3.0](https://a2a-protocol.org/v0.3.0/specification/) 同步 `message/send` 和结构化 DataPart 子集，工具使用 [MCP stdio](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)。不支持任务轮询、流式消息和文件输入。

- `GET /.well-known/agent-card.json` 返回服务能力。
- `GET /health` 检查本机 MCP 连通性。成功只代表本机进程正常，外部来源仍可能限流。
- `POST /` 接受服务间 JSON 请求。主应用应设置至少 15 秒超时。下例会访问真实来源，离线模式除外。

```json
{
  "jsonrpc": "2.0",
  "method": "message/send",
  "id": "request-1",
  "params": {
    "message": {
      "kind": "message",
      "role": "user",
      "messageId": "request-1",
      "parts": [{
        "kind": "data",
        "data": {
          "request_id": "request-1",
          "query": "quantum computing",
          "sources": ["openalex", "arxiv"],
          "year_range": [2020, null],
          "language": "en",
          "limit": 10
        }
      }]
    }
  }
}
```

关键词最多 1000 字符，来源可单选或双选。年份范围允许不填、单边为空或两端均为空。语种可选 `all`、`en`、`zh`。条数为 1 至 50，默认 20。

结果位于 `result.parts[0].data`，包括 `request_id`、`items`、`statuses`。每个来源状态为 `ok`、`timeout` 或 `failed`。单源等待上限 12 秒，`count` 为该来源过滤后、合并前的条数。`ok` 且条数为零表示无匹配。arXiv 按标题摘要估计语种，仅对有限候选后过滤，可能漏掉匹配论文。

按各来源名次交替合并，先匹配 DOI，再匹配来源与编号，合并可用链接。年份相同、规范化题名相似度不低于 0.92 的可见记录只标记 `possible_duplicate`。主应用仍需验证链接并处理全文获取。

## 离线验证

在 `search_agent` 目录运行。测试会启动同仓库 `search_mcp` 的虚拟环境，使用固定题录，不需要公网。

```powershell
.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q
.venv/Scripts/ruff.exe check --no-cache agent tests
```
