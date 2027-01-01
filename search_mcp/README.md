# 学术检索 MCP

在 [来源适配器](mcp_server/adapters.py) 中查看各平台的请求参数和题录字段映射。

本目录为独立 uv 项目。检索 Agent 启动一个常驻 stdio 子进程并发现两个只读工具。服务不监听网络端口，不读取主应用的数据库、用户密钥或 PDF。结果中的网址只作为题录信息返回，下载前由主应用另行校验。

## 安装与检查

在仓库根目录执行以下 PowerShell 命令。

```powershell
uv sync --project search_mcp --locked --python 3.12
search_mcp/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider search_mcp/tests
search_mcp/.venv/Scripts/ruff.exe check --no-cache search_mcp/mcp_server search_mcp/tests
```

正常使用时由 `search_agent` 自动启动。手动接入其他 MCP 客户端时，将工作目录设为本目录，命令设为本目录内 `.venv/Scripts/python.exe` 的绝对路径，参数为 `-X utf8 -m mcp_server`。Linux 环境使用 `.venv/bin/python`。标准输出仅传输协议消息。

## 输入输出

| 工具 | 公共参数 | 专属参数 |
| --- | --- | --- |
| `search_openalex` | `query`、`limit`、`year_from`、`year_to` | `language` 可选 en 或 zh |
| `search_arxiv` | 同上 | 无。语种由标题和摘要中的汉字比例估计，供 Agent 后过滤，其他语种可能被误判为英文 |

检索词长度为 1～1000，条数默认为 20，范围为 1～100。起止年份可单独省略。OpenAlex 以发表年份过滤，arXiv 以提交年份过滤。arXiv 的多词查询默认取交集，双引号表示短语，也可用 AND、OR、ANDNOT。两者都只请求第一页，不保证返回条数达到上限。

`structuredContent.items` 返回题名、作者数组、年份、来源、来源标识、DOI、摘要、语种、引用量、落地页、开放 PDF 与链接集合。arXiv 的来源标识不含版本号，链接保留版本。缺少引用量时返回 null。零命中的 `items` 为空数组且 `error` 为 null。发生错误时只返回稳定错误码，不透传检索 URL、凭据或原始响应。

| 错误码 | 含义 |
| --- | --- |
| INVALID_QUERY | 检索条件无效 |
| SOURCE_AUTH_REQUIRED | 来源要求有效凭据 |
| SOURCE_RATE_LIMITED | 来源限流 |
| SOURCE_TIMEOUT | 请求或排队超时 |
| SOURCE_UNAVAILABLE | 来源连接异常或状态异常 |
| SOURCE_INVALID_RESPONSE | 来源响应缺损、格式不符合预期或超出 8 MiB |

## 运行方式

Compose 将两个 Python 环境放在同一个 `agent` 镜像中。MCP 由 Agent 管理，无独立容器或端口。云端默认 `SEARCH_MCP_FIXTURE=0`，通过健康检查只说明 MCP 可以响应探活。验证真实检索时同时核对两个来源的状态，演示页不能作为来源可用的证据。

- 默认直接通过 HTTPS 访问 [OpenAlex works](https://help.openalex.org/api/) 和 [arXiv Atom API](https://info.arxiv.org/help/api/user-manual.html)。不跟随重定向，不使用系统代理。每次请求时限 8 秒，单个 MCP 进程的 arXiv 请求串行且起始时间至少相隔 3 秒，含排队最多 10 秒。部署时共用一个进程以维持该频率。
- 可向检索 Agent 提供平台的 `OPENALEX_API_KEY`，由其传入 MCP。未设置时按 [OpenAlex 匿名访问额度](https://help.openalex.org/api/authentication/) 发起请求。不要传入用户的模型密钥。
- 离线联调时在启动 Agent 前设置 `$env:SEARCH_MCP_FIXTURE='1'`。此模式忽略关键词内容，仅返回 2024 和 2025 年虚构的中英文题录，包含跨来源同 DOI 及同题异 DOI。恢复真实检索时设为 `'0'` 后重启 Agent。默认 pytest 使用本地样例和模拟 HTTP 响应。
