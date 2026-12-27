# 研页 · 智能论文辅助系统

已实现个人论文库、账号、课题、原文阅读、双来源检索、收藏及个人模型设置。当前用于本机开发。翻译和向量化安排在第三阶段。

[检索原型](http://127.0.0.1:5173/demo/search) · [模型设置原型](http://127.0.0.1:5173/demo/settings) · [第二阶段验收记录](docs/16-第二阶段验收记录.md)

[进入论文库](http://127.0.0.1:5173/) · [无需登录的交互原型](http://127.0.0.1:5173/demo) · [API 文档](http://127.0.0.1:8000/docs) · [健康检查](http://127.0.0.1:5173/api/v1/health)

![个人论文库](docs/preview/library.png)

[登录页](docs/preview/login.png) · [上传弹窗](docs/preview/upload.png) · [阅读器](docs/preview/reader.png) · [手机布局](docs/preview/mobile.png)

## Windows 本机启动

当前工作区已安装依赖并完成首次迁移。确认虚拟机 PostgreSQL 在线，在 PowerShell 项目根目录执行以下命令。若已经启动，直接打开链接即可。

```powershell
.\start-dev.ps1
```

脚本使用 uv、Python 3.12、Node.js 和 npm。它会打印检索、API 和前端的 PID 与访问地址，日志位于 .local。默认 5173 不可用时自动尝试 15173，请按脚本输出替换本文链接端口。也可传入 -ApiPort 8010 -WebPort 15173 -AgentPort 8101。前端经同源 /api 访问后端。进程仅监听 127.0.0.1。

原型使用虚构资料，演示内的修改在刷新后失效。实际使用请在注册页创建账号，密码 15～64 个字符。登录后点侧栏加号建立课题，在课题内上传 PDF 或关联已有论文。点击题名阅读，行末菜单可补传版本、修改题录和回看历史。每人 500 MB，单文件 30 MB，按十进制计量。

## 存储和换机

- PostgreSQL 位于指定的虚拟机。项目库为 thesis_assistant，账号为 thesis_app，业务表位于 public。项目不使用保险项目账号运行。连接串和签名密钥仅保存在被 Git 忽略的 backend/.env，系统环境变量优先。
- 原件位于运行后端的电脑上，默认目录为 backend/private。备份或迁移时同时保存数据库和原件，并单独保护配置。数据库备份本身不含 PDF 文件。
- 换机后参照 [环境变量样例](backend/.env.example) 配置专用库和随机签名密钥，执行 `uv sync --locked`（backend 目录）及 `npm install`（web 目录）。仅在需要迁移时从根目录运行 `.\start-dev.ps1 -Migrate`。没有 .env 和 DATABASE_URL 时脚本使用独立的本机 SQLite 开发库，不会读取虚拟机数据；未显式设置签名密钥时会在 backend/.local 下生成并复用本机开发密钥，删除该文件会使已有登录失效。
- Milvus 地址已预留。关键词检索通过独立服务访问 OpenAlex 和 arXiv。智能扩词和筛选需要在模型设置页配置个人密钥、测试连接并指定模型；DeepSeek 预设会关闭默认思考模式，以保证短 JSON 的输出额度，模型 ID 以服务商当前模型列表为准（本次验证可用 `deepseek-flash`、`deepseek-v4-pro`）。密钥密文保存在本机浏览器，测试连接和模型调用可能产生费用。

## 验收

[测试说明](tests/README.md) · [第一阶段验收记录](docs/15-第一阶段验收记录.md) · [后续阶段](docs/12-开发阶段与验收计划.md)

前端构建在 web 下执行 `npm run build`。浏览器验收需要本机 Chrome 和带 Playwright 的 Python。先启动前端，若端口为 15173，先设置 `$env:WEB_PORT='15173'`。随后在根目录执行 `python tests/browser_smoke.py`。测试运行独立 API，将浏览器请求转入临时 SQLite 库。修复项回归在构建后执行 `python web/tests/search_regressions.py`，全程使用页面内模拟接口。
