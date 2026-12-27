# 第一、二阶段接口验收

从项目根目录运行，先在 `backend` 完成 `uv sync --locked`。无需启动 Web 服务或配置外部密钥。

```powershell
backend/.venv/Scripts/python.exe -m pytest -q -s -p no:cacheprovider tests
backend/.venv/Scripts/ruff.exe check --no-cache tests
```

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

如果本机已经按项目部署配置了 `backend/.env`，也可以新开 PowerShell，选择独立 schema 模式。该模式仅允许本机或指定虚拟机 `192.168.150.101` 上的 `thesis_app` 角色访问 `thesis_assistant`，需要创建 schema 的权限。每次新建随机名称的 schema，检索路径仅包含该 schema，不复用 public 表。两种 PostgreSQL 模式不能同时启用。

```powershell
$env:TEST_PG_SCHEMA = '1'
$env:FULL_QUOTA = '1'
backend/.venv/Scripts/python.exe -m pytest -q -s -p no:cacheprovider tests
```

| 用例 | 验收内容 |
|---|---|
| 注册与登录 | 密码 14、15、64、65 字符边界，中文与空格，重复账号，两次密码不一致，登录限流，退出后旧令牌失效 |
| 账号与课题 | 同一份原件跨两个课题复用，重复关联，同账号只计一次，不同账号各自计量，跨账号读取及改写被拒绝 |
| 题录与版本 | DOI、来源编号、文件摘要去重，同名不同来源编号不自动合并，补录题录与历史原件可读 |
| PDF 阅读 | 文件字节范围与响应头匹配，越界返回 416，未登录拒绝读取 |
| 文件边界 | 非 PDF 拒绝，30 MB 成功，31 MB 失败后原版本与用量保持不变 |
| 并发配额 | 预填至仅余 10 MB，同时提交两个不同的 10 MB 文件，仅一个成功，另一个返回 QUOTA_EXCEEDED，最终用量等于上限 |
