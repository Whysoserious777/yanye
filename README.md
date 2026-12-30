# 研页 · 智能论文辅助系统

[单机 Docker 部署与验收](deploy/README.md) · 日常 Windows 开发仍可直接运行 `start-dev.ps1`，无需本机 Docker。

已实现个人论文库、账号、课题、原文阅读、双来源检索、收藏及个人模型设置。支持 Windows 本地开发和阿里云 ECS 私有试运行。开发版已接入解析、翻译、总结与问答；向量化仍待后续阶段。

[产品需求](docs/05-产品需求文档-V1.0.md) · [当前接口与规划](docs/08-后端%20API%20接口设计.md) · [第三阶段实施与验收](docs/12-开发阶段与验收计划.md#stage3)

当前已完成按业务分包和模型网关重构。主应用采用 Vue 3、TypeScript、Vite、Pinia、Element Plus 与 FastAPI。近期部署工作包括自动发布、云端业务验收和备份恢复演练。开发版已接入[3.3 论文翻译](docs/20-论文翻译验收记录.md)、[3.2 论文解析](docs/19-论文解析验收记录.md)与[3.4 总结和问答](docs/21-总结与选段问答验收记录.md)（模拟联调通过，真实服务待验），3.1 已接入 PostgreSQL 任务表、独立 Worker 和[任务中心](http://127.0.0.1:5173/tasks)。登录后可以运行模拟任务，见[验收记录](docs/18-任务中心验收记录.md)。ECS 仍为 2.5，论文解析、翻译、总结、问答与手动建索引尚未上线；本地开发版可体验总结、选段问答与读取已解析全文的开发版全文问答。

## 选择运行环境

| 用途 | 如何进入 | 账号与原件 |
|---|---|---|
| 使用已部署的研页 | 按[隧道说明](deploy/README.md#tunnel)连接后打开[登录页](http://127.0.0.1:18080/login)或[注册页](http://127.0.0.1:18080/register) | ECS 上独立的 PostgreSQL 和 PDF 卷，首次使用需注册 |
| 修改代码并调试 | 启动开发库和下方 Windows 脚本，按终端打印的地址访问 | 默认开发方案使用虚拟机数据库和本机 PDF 目录 |
| 体验界面 | 打开对应站点的 `/demo`，例如[云端演示](http://127.0.0.1:18080/demo) | 使用演示数据，不需要登录 |

访问 ECS 时电脑只需浏览器和 SSH 隧道，开发虚拟机、Docker Desktop 和本地应用都可以关闭。两套环境不会自动同步代码、账号、模型配置或论文。云端验证范围见[试部署记录](docs/17-ECS试部署验收记录.md)。

### 本地开发快捷入口

[检索原型](http://127.0.0.1:5173/demo/search) · [模型设置原型](http://127.0.0.1:5173/demo/settings) · [第二阶段验收记录](docs/16-第二阶段验收记录.md)

[进入论文库](http://127.0.0.1:5173/) · [无需登录的交互原型](http://127.0.0.1:5173/demo) · [API 文档](http://127.0.0.1:8000/docs) · [健康检查](http://127.0.0.1:5173/api/v1/health)

![个人论文库](docs/preview/library.png)

[登录页](docs/preview/login.png) · [上传弹窗](docs/preview/upload.png) · [阅读器](docs/preview/reader.png) · [手机布局](docs/preview/mobile.png)

## Windows 本机启动

从 2.5 升级时，先核对 backend/.env 指向开发库并备份，首次执行 `.\start-dev.ps1 -Migrate` 新增任务表。以后按下方方式启动。确认虚拟机 PostgreSQL 在线，在 PowerShell 项目根目录执行以下命令。若已经启动，直接打开链接即可。

```powershell
.\start-dev.ps1
```

脚本使用 uv、Python 3.12、Node.js 和 npm。它会打印检索、API、Worker 和前端的 PID 及各服务访问地址，Worker 不监听端口，日志位于 .local。默认 5173 不可用时自动尝试 15173，请按脚本输出替换本文链接端口。也可传入 -ApiPort 8010 -WebPort 15173 -AgentPort 8101。前端经同源 /api 访问后端。进程仅监听 127.0.0.1。

原型使用虚构资料，演示内的修改在刷新后失效。实际使用请在注册页创建账号，密码 8～16 个字符。登录后点侧栏加号建立课题，在课题内上传 PDF 或关联已有论文。点击题名阅读，行末「删除论文」经确认会永久清除题录、课题关联、解析任务和结果，未被其他论文引用的原件同步清理。每篇论文只绑定一份 PDF，仅无全文时可补传。上传时浏览器在本地识别题录，已有论文可在「编辑题录」中点击「从 PDF 补全空缺信息」。默认每人 500 MB、单文件 30 MB，按十进制计量，实际限制由后端返回。

## 本地开发存储和换机

- PostgreSQL 位于指定的虚拟机。项目库为 thesis_assistant，账号为 thesis_app，业务表位于 public。项目不使用保险项目账号运行。连接串和签名密钥可通过环境变量或被 Git 忽略的 `backend/.env` 提供，环境变量优先。开发密钥回退规则见下文。
- 原件位于运行后端的电脑上，默认目录为 backend/private。备份或迁移时同时保存数据库和原件，并单独保护配置。数据库备份本身不含 PDF 文件。
- 换机后参照 [环境变量样例](backend/.env.example) 配置专用库和随机签名密钥，执行 `uv sync --locked`（backend 目录）及 `npm install`（web 目录）。仅在需要迁移时从根目录运行 `.\start-dev.ps1 -Migrate`。没有 .env 和 DATABASE_URL 时脚本使用独立的本机 SQLite 开发库，不会读取虚拟机数据；未显式设置签名密钥时会在 backend/.local 下生成并复用本机开发密钥，删除该文件会使已有登录失效。
- Milvus 地址已预留。关键词检索通过独立服务访问 OpenAlex 和 arXiv。智能扩词和筛选需要在模型设置页填写地址和 API Key，点击连接后下拉选模型，验证并保存后设置主模型。DeepSeek 预设会关闭默认思考模式，以保证短 JSON 的输出额度，模型 ID 以服务商当前模型列表为准（历史付费验收使用 `deepseek-flash`）。密钥密文保存在本机浏览器，测试连接和模型调用可能产生费用。
- 支持 OpenAI、DeepSeek、通义千问与自定义 Chat Completions 兼容接口。官方预设限制目标地址，千问可填写百炼地域或工作空间地址。中转服务请选择自定义，核对接收密钥和论文内容的目标域名。基础地址不附加 `/chat/completions`。

## 验收

[测试说明](tests/README.md) · [第一阶段验收记录](docs/15-第一阶段验收记录.md) · [后续阶段](docs/12-开发阶段与验收计划.md)

前端构建在 web 下执行 `npm run build`。浏览器验收需要本机 Chrome 和带 Playwright 的 Python。先启动前端，若端口为 15173，先设置 `$env:WEB_PORT='15173'`。随后在根目录执行 `python tests/browser_smoke.py`。测试运行独立 API，将浏览器请求转入临时 SQLite 库。修复项回归在构建后执行 `python web/tests/search_regressions.py`，全程使用页面内模拟接口。
