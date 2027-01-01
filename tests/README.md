# 第一、二阶段与 3.1～3.4 接口验收

浏览器交互用例另见 [web/tests](../web/tests)。

任务验收使用 `tests/test_tasks.py`，覆盖账号隔离、幂等、并发领取、取消、风险确认及断点重试。浏览器测试 `python web/tests/task_ui.py` 仅用于本机独立验收环境，端口及数据说明见[任务中心验收记录](../docs/18-任务中心验收记录.md)。

阅读助手验收使用 `tests/test_reading.py`，覆盖单篇总结等待内部解析且不新增任务中心条目、解析复用、取消后不再调用模型、服务重启后重新授权、中断风险确认、长文分块合并、选段问答只发送选段、全文问答读取已解析全文并分块合并、未解析/超长错误、证据回填与越权访问。说明见[总结与选段问答验收记录](../docs/21-总结与选段问答验收记录.md)。

## 选择验收环境

以下自动化命令面向开发环境。不要把测试库连接指向 ECS 业务库。云端只读检查通过[SSH 隧道](../deploy/README.md#tunnel)访问网关，检查结果按[ECS 验收记录](../docs/17-ECS试部署验收记录.md)单独登记。

```powershell
Invoke-RestMethod http://127.0.0.1:18080/api/v1/health
```

预期 status 为 ok。真实业务验收需使用专用测试账号，模型调用另行确认费用。

## 本地接口测试

从项目根目录运行，先在 `backend` 完成 `uv sync --locked`。无需启动 Web 服务或配置外部密钥。

```powershell
backend/.venv/Scripts/python.exe -m pytest -q -s -p no:cacheprovider tests
backend/.venv/Scripts/ruff.exe check --no-cache tests
```

前端纯逻辑回归在 `web` 目录执行 `npm test`，验证译文分页分组、行内标记解析、阅读助手引用切分与高亮坐标校验。浏览器组件测试 `python web/tests/pdf_layer_ui.py` 需本地 Vite 开发服务，只验证 pdf.js 文字层选段与高亮；完整阅读助手页面流程 `python web/tests/reading_ui.py` 需 15331 独立服务，模型与阅读接口由页面内模拟响应替代，不调用真实模型，覆盖顶部问答默认全文模式、无选段提问、选段问答与证据回跳。

测试使用 FastAPI TestClient 调用真实业务路由。每次新建独立临时目录，运行 Alembic 迁移并使用虚构的账号、题录与 PDF。默认采用 SQLite 文件，忽略开发环境的数据库连接和原件目录。控制台输出本次数据路径，便于检查失败现场。测试结束保留文件和数据库。

## PostgreSQL 与 500 MB 完整验收

以新开的 PowerShell 窗口执行。预先准备空的本机验收库，名称以 `test_` 开头。连接字符串中的用户名、端口与库名按实际部署填写，凭据可使用本地 PostgreSQL 密码文件。

```powershell
$env:TEST_DATABASE_URL = 'postgresql+psycopg://tester@127.0.0.1:5432/test_stage_one'
$env:FULL_QUOTA = '1'
backend/.venv/Scripts/python.exe -m pytest -q -s -p no:cacheprovider tests
```

这两个环境变量可分别设置。普通回归采用 30 MB 账号上限，完整验收将账号上限设为 500 MB。两者都实际上传 30 MB 和 31 MB 的样本。完整验收会在临时目录保留约 530 MB 的原件，建议预留 1 GB 可用空间。重复运行 PostgreSQL 验收请另建空测试库。

## 真实模型付费联调

默认跳过，只有显式提供真实密钥才执行三次小请求：连接测试、扩词和单篇筛选。密钥只从进程环境读取，不写入数据库、日志或仓库；运行后请从当前终端清除环境变量，并在聊天等不安全渠道暴露过密钥时轮换。

```powershell
$env:LIVE_MODEL_KEY='<你的密钥>'
$env:LIVE_MODEL_MODEL='deepseek-flash'
backend/.venv/Scripts/python.exe -m pytest -q -s -p no:cacheprovider tests/test_live_model.py
```

默认服务地址为 DeepSeek 的 `https://api.deepseek.com/v1`，可用 `LIVE_MODEL_BASE_URL` 和 `LIVE_MODEL_PROVIDER` 覆盖。DeepSeek 预设请求会关闭默认思考模式；若模型仍因输出上限截断，接口返回 `OUTPUT_TRUNCATED`，不会当作普通格式错误。

### 模型厂商适配回归

从项目根目录运行 `backend/.venv/Scripts/python.exe -m pytest -q tests/test_providers.py tests/test_hardening.py`，请求使用模拟响应，无需真实密钥。前端构建后运行 `python web/tests/search_ui.py`，覆盖预览期间切页和已付费请求返回缓存页。

官方预设在保存及发送前校验地址。OpenAI 使用 `max_completion_tokens`，DeepSeek 关闭思考，千问只对适配器列出的混合思考模型发送 `enable_thinking=false`。千问支持百炼地域与工作空间地址。其他网关选择自定义并填写基础地址，使用通用 Chat Completions 参数。连接测试仅验证非空文本响应，扩词和筛选还需要模型按要求生成 JSON。系统不会自动更换服务商或重试付费请求。

如果本机已经按项目部署配置了 `backend/.env`，也可以新开 PowerShell，选择独立 schema 模式。该模式仅允许本机或指定虚拟机 `192.168.150.101` 上的 `thesis_app` 角色访问 `thesis_assistant`，需要创建 schema 的权限。每次新建随机名称的 schema，检索路径仅包含该 schema，不复用 public 表。两种 PostgreSQL 模式不能同时启用。

```powershell
$env:TEST_PG_SCHEMA = '1'
$env:FULL_QUOTA = '1'
backend/.venv/Scripts/python.exe -m pytest -q -s -p no:cacheprovider tests
```

| 用例 | 验收内容 |
|---|---|
| 注册与登录 | 密码 7、8、16、17、64 字符边界，中文与空格，重复账号，两次密码不一致，登录限流，退出后旧令牌失效 |
| 账号与课题 | 同一份原件跨两个课题复用，重复关联，同账号只计一次，不同账号各自计量，跨账号读取及改写被拒绝 |
| 题录与版本 | DOI、来源编号、文件摘要去重，同名不同来源编号不自动合并，补录题录与历史原件可读 |
| PDF 阅读 | 文件字节范围与响应头匹配，越界返回 416，未登录拒绝读取 |
| 文件边界 | 非 PDF 拒绝，30 MB 成功，31 MB 失败后原版本与用量保持不变 |
| 并发配额 | 预填至仅余 10 MB，同时提交两个不同的 10 MB 文件，仅一个成功，另一个返回 QUOTA_EXCEEDED，最终用量等于上限 |
