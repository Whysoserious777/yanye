# 研页单机试部署

相关文件包括 [环境初始化](init-env.sh)、[数据库初始化](init.sql) 和 [Nginx 配置](nginx.conf)。

## 访问已经运行的 ECS

当前实例已完成首次初始化，直接按下方步骤连接即可。首次部署和后续运维使用不同账号，研页登录页只接受产品账号。

<a id="tunnel"></a>

### Windows 建立 SSH 隧道

在已配置专用密钥和独立主机记录的电脑上执行。首次连接新电脑时先通过可信的 ECS 控制台核对并保存主机公钥。若 18080 已有可用隧道，直接使用原连接。

```powershell
$ecs = Read-Host '输入 ECS 当前公网 IP'
ssh.exe -N -L 127.0.0.1:18080:127.0.0.1:18080 -i "$HOME/.ssh/yanye_deploy" -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=~/.ssh/yanye_known_hosts -o HostKeyAlgorithms=ssh-ed25519 -o ExitOnForwardFailure=yes "deploy@$ecs"
```

保持窗口打开，访问[登录页](http://127.0.0.1:18080/login)或[注册页](http://127.0.0.1:18080/register)。首次注册的用户名去除首尾空白后为 1～64 个字符，当前源码的密码长度为 8～16 个字符，已部署的 2.5 版仍为 15～64 个字符。关闭前台隧道可按 Ctrl+C，ECS 服务继续运行。电脑重启后重新建立连接。

### 已配置的受限账号

另开 SSH 会话登录 deploy 后执行。以下命令仅适用于已由管理员配置专用命令和 sudoers 规则的实例，源码包不会自动安装这些权限。

```bash
sudo -n -l
sudo -n /usr/local/sbin/yanye-ctl status
curl -fsS http://127.0.0.1:18080/api/v1/health
```

| 传给 yanye-ctl 的参数 | 作用 |
|---|---|
| `status` | 查看全部项目容器和健康状态 |
| `build-api`、`build-agent`、`build-web` | 分别构建服务器现有源码，建议依次执行 |
| `up` | 使用已有镜像启动或更新容器并等待健康，不构建、不拉取。可能重建容器，API 启动会运行迁移 |

管理员维护 `/root/yanye`、`/usr/local/sbin/yanye-ctl` 和 `/etc/sudoers.d/yanye-deploy`。不要把构建目录或受限脚本交给 deploy 写入。更新前先确认版本及可恢复备份。首次部署验证见[验收记录](../docs/17-ECS试部署验收记录.md)。

### 源码发布工具（待云端安装与切换演练）

使用 Python 3.10 或更高版本，在本地项目根目录运行。以下各操作按需单独执行。

```powershell
python deploy/release.py plan
$env:YANYE_HOST = Read-Host 'ECS 公网 IP'
python deploy/release.py stage
```

`plan` 仅计算本地版本。未提交的改动也会打包，请先审阅源码及测试结果，不要在代码中硬编码秘密。`stage` 只上传工具本身。管理员审阅脚本后，将它复制至 root 独占位置，对照本机 SHA-256 验证副本，再以 root 所有、0755 权限安装到 `/usr/local/sbin/yanye-release` 并执行该路径加 `install`。这会增加三项免密操作，持有部署密钥者能够发布可读写业务数据的应用代码，仅授权可信维护者。

| 安装后从本地执行 | 作用 |
|---|---|
| `python deploy/release.py check` | SSH 传输应用源码并核对摘要和固定文件，不构建、不切换 |
| `python deploy/release.py publish` | 重新打包校验，依次构建 agent、api、web，保存旧镜像引用，更新应用容器并验证网关 |
| `python deploy/release.py rollback` | 切换到上一次成功操作前的三份应用镜像，重复执行会在最近两版间切换 |

工具只传输指定的应用源码和固定文件摘要。部署配置、迁移、依赖清单和锁文件沿用服务器版本，摘要变化需管理员另行审核。文档、测试目录、数据库、PDF 和环境文件不随包发布。构建失败不切换，切换失败尝试恢复旧镜像。切换可能短暂中断服务，连接中断后先检查容器状态。回退不恢复数据。

版本目录在 `/root/yanye-releases`，历史镜像及文件不会自动清理。发布前检查磁盘余量。启用版本化发布后只用旧工具的 status 查询状态，避免旧 up 命令重新启用初始镜像。

### 常见问题

- 本机连不上时，先在 ECS 检查上面的健康接口，再检查电脑的 SSH 连接。服务器回环地址和电脑回环地址由隧道相连。
- 8080 属于早期 Nginx 测试。研页使用 18080，无需新增公网应用端口。
- 能打开演示页但看不到论文时，确认进入了正确环境的 `/library` 并登录。开发机和 ECS 账号相互独立。
- 开发环境可直接访问 8000 的 Swagger。云端网关只代理 `/api/`，检查时确认返回 JSON。

在 ECS 的 Ubuntu 终端执行。需要 Docker、Compose v2.20+、OpenSSL 和 curl。日常 Windows 开发沿用原脚本，云服务器独立运行。首次部署创建空库，不导入本地账号或 PDF。

## 新实例首次启动（管理员）

仅使用经核对的源码包，确保文件和目录不允许组或其他用户写入。当前实例历史上传路径为 `/yanye.tar.gz`，与 root 家目录 `/root` 下的同名文件不同。下例假定新实例管理员已把包上传至自己的家目录，在全新目录解压。以下命令分段执行，若报错先检查原因。

```bash
docker compose version
mkdir -p ~/yanye
tar -xzf ~/yanye.tar.gz -C ~/yanye
cd ~/yanye
sh deploy/init-env.sh
docker compose config -q
```

脚本只在根目录没有 .env 时生成三份随机凭据，须单独保密备份。不要覆盖或把开发机的 backend/.env 复制过来。PostgreSQL 仅首次初始化空卷时设置密码。可选在根目录 .env 填写 OPENALEX_API_KEY，仅交给检索服务。不要写入用户模型密钥。构建需要连接 Docker Hub、GHCR、PyPI 和 npm。小内存服务器建议依次构建。

```bash
docker compose build api && docker compose build agent && docker compose build web
docker compose up -d --wait --wait-timeout 180
docker compose ps
curl -fsS http://127.0.0.1:18080/api/v1/health
curl -fsS http://127.0.0.1:18080/search | grep title
```

四个服务应显示 healthy，健康接口应返回 {"status":"ok"}。若失败执行 `docker compose logs --tail 60 api agent web db`，分享前遮盖敏感内容。

## 服务如何配合

Dockerfile 的 api 和 agent 阶段按各自 uv.lock 安装依赖。Agent 按原目录结构启动 stdio MCP。API 通过 SEARCH_AGENT_HOST=agent 查找容器，开发模式默认仍连接 127.0.0.1。数据库就绪后单个 API 进程先执行 Alembic 迁移，再启动服务。数据库管理员和应用账号分离。

frontend 阶段使用 npm ci 构建 Vue，web 阶段把 dist 复制给 Nginx。浏览器访问 /search 等路由时返回前端页面，/api/ 请求按原路径转发到 api:8000。PDF 上传仍由 API 控制大小和权限。只有网关发布端口，绑定 ECS 本机 18080，不影响原有 8080 测试容器。

## 其他实例的隧道示例与管理员操作

若已配置 SSH 登录且安全组允许自己的来源，可在本机 PowerShell 执行 `ssh -N -L 127.0.0.1:18080:127.0.0.1:18080 用户名@服务器公网IP`，保持窗口打开，浏览器访问 http://127.0.0.1:18080 。Workbench 临时免密登录不自动赋予本地 SSH 访问权。只有 Workbench 时可先用上面的 curl 检查。无需开放 18080。对外提供服务前另配 HTTPS 网关和访问控制，勿通过公网明文 HTTP 登录或传递模型密钥。

管理员进入 ~/yanye 后，使用 `docker compose stop` 暂停，使用 `docker compose up -d --wait` 重新启动。数据库和 PDF 分别保存在 database、papers 命名卷。升级前暂停业务写入、备份数据库和 PDF，保留 .env 与原 Compose 项目名。当前不包含 Worker、Milvus 或 Ollama。
