# 后端 API 接口设计

## 当前可调用接口

以下 54 个开发版操作取自 `app.main:app` 生成的 OpenAPI，使用完整路径。请求字段与响应示例可在本地开发 API 启动后查看 [Swagger](http://127.0.0.1:8000/docs)。第 1～4 节描述首版目标，未列在此表的任务、授权、材料、写作及管理接口仍待开发。

**ECS 路径**　SSH 隧道建立后可检查[网关健康接口](http://127.0.0.1:18080/api/v1/health)。Nginx 仅把 `/api/` 前缀交给 FastAPI，保留完整路径。裸 `/health`、`/docs` 和 `/openapi.json` 不经此代理，浏览器可能收到前端 HTML。2.5 健康检查会查询 account 和 model_profile 表，3.1 还会检查 job 和 job_step，无法据此判断外部检索或模型是否可用。

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/v1/me/mineru` | 是否记住论文解析授权 remembered |
| POST | `/api/v1/me/mineru/revoke` | 撤销长期授权 |
| GET | `/api/v1/versions/{version_id}/parse` | 状态、授权、文件版本及分页段落，支持 cursor 与 limit |
| POST | `/api/v1/versions/{version_id}/parse` | UUID 请求头 Idempotency-Key，布尔字段 approve、remember、confirm_risk 默认 false。返回解析任务或 ready。取消沿用任务中心，重试从原文页发起 |
| POST | `/api/v1/jobs` | 3.1 模拟任务，Idempotency-Key 为 UUID，kind 为 mock，scenario 可选 success、confirm、fail、unknown |
| GET | `/api/v1/jobs` | 本账号分页任务及 unread_count |
| GET | `/api/v1/jobs/{job_id}` | 任务、尝试次数 attempt 和步骤 steps |
| POST | `/api/v1/jobs/{job_id}/{action}` | cancel、read、continue、retry，JSON 携带 attempt，结果未知时重试另传 confirm_risk 为 true |
| POST | `/api/v1/search` | 检索学术论文 |
| POST | `/api/v1/search/save` | 收藏论文并尝试下载全文 |
| POST | `/api/v1/papers/{paper_id}/fetch` | 重新获取公开全文 |
| GET | `/api/v1/models` | 查看模型配置 |
| POST | `/api/v1/models/discover` | 仅传 provider、base_url 与 X-Model-Key 请求头，读取服务商 GET /models，返回 models 数组。404、405、501 时返回 manual=true 允许手填，不代表认证成功 |
| POST | `/api/v1/models` | 新建模型配置 |
| PUT | `/api/v1/models/settings` | 保存模型偏好 |
| PUT | `/api/v1/agent-bindings/{role}` | 设置角色模型 |
| PATCH | `/api/v1/models/{pid}/name` | 仅改未使用配置的名称，传 name、previous_name、revision，保留连接版本和测试状态 |
| PATCH | `/api/v1/models/{pid}` | 修改模型配置 |
| DELETE | `/api/v1/models/{pid}` | 删除未使用的模型配置 |
| POST | `/api/v1/models/{pid}/test` | 测试模型连接 |
| POST | `/api/v1/search/preview` | 预估检索调用用量 |
| POST | `/api/v1/search/{kind}` | 执行智能扩词或筛选 |
| POST | `/api/v1/auth/register` | 注册账号 |
| POST | `/api/v1/auth/login` | 登录 |
| POST | `/api/v1/auth/logout` | 退出登录 |
| POST | `/api/v1/me/password` | 修改密码 |
| GET | `/api/v1/me` | 查看个人信息 |
| PATCH | `/api/v1/me` | 修改昵称 |
| POST | `/api/v1/projects` | 新建课题 |
| GET | `/api/v1/projects` | 查询课题列表 |
| PUT | `/api/v1/projects/{project_id}/papers/{paper_id}` | 关联已有论文 |
| GET | `/api/v1/projects/{project_id}/papers` | 查询课题论文 |
| GET | `/api/v1/papers` | 查询论文列表 |
| POST | `/api/v1/papers` | 保存题录或上传论文 |
| GET | `/api/v1/papers/{paper_id}` | 查看论文详情 |
| PATCH | `/api/v1/papers/{paper_id}` | 编辑论文题录 |
| DELETE | `/api/v1/papers/{paper_id}` | 删除本人论文、关联与解析数据。返回 cleanup_pending 表示是否仍需重试清理原件。记录不存在或不属于本人时返回 404。 |
| POST | `/api/v1/papers/{paper_id}/versions` | 补传首份 PDF，已有全文返回 409 |
| GET | `/api/v1/versions/{version_id}/file` | 阅读指定版本的原文 |
| GET | `/api/v1/me/storage` | 查询个人存储空间 |
| GET、POST | `/api/v1/versions/{version_id}/summary` | GET 返回最近一次成功的单篇总结（含证据）、当前活动操作与最近一次操作；POST 传 profile_id、revision、language、approve_parse、remember_parse、confirm_risk 及 X-Model-Key 请求头 → 202 operation_id。等待内部解析不新增任务中心条目 |
| POST | `/api/v1/versions/{version_id}/ask` | 问答：mode（selection/fulltext）、question、language、profile_id、revision 及 X-Model-Key 请求头；选段模式还需 selection {text, page_no}，全文模式省略 selection。返回 answer、sufficient、mode、language、evidence。未解析时全文模式返回 409 PARSE_REQUIRED，解析中返回 409 PARSE_PENDING |
| GET | `/api/v1/operations/{op_id}` | 查询短操作状态、内部解析状态、脱敏错误与结果 |
| POST | `/api/v1/operations/{op_id}/cancel` | 取消等待解析、待执行或执行中的总结；取消后迟到响应不写回 |
| POST | `/api/v1/operations/{op_id}/authorize-models` | 服务重启后凭原操作编号、profile_id、revision 及 X-Model-Key 重新授权执行，不重复计费 |
| GET | `/api/v1/evidence/{evidence_id}` | 校验归属后返回页码、段落号、字符区间、原句与解析坐标 |
| GET | `/health` | 检查服务与数据库 |
| GET | `/api/v1/health` | 检查服务与数据库 |

### 当前调用规则

- 新建与编辑配置时，网页通过 X-Model-Key 提交 API Key。后端先用固定短消息测试对话，通过后保存并标记 tested。省略该头时只保存待测试配置。
- `PATCH /me` 只改昵称。模型列表与偏好通过 `GET /models` 读取，`PUT /models/settings` 保存主模型、角色覆盖、费用模式和阈值。修改和测试配置在请求体传 `revision`，删除通过查询参数传 `revision`。使用中返回 `409 PROFILE_IN_USE`，版本过期返回 `409 STALE_PROFILE`。
- 关键词检索无需模型。收藏用 `POST /search/save` 传回带签名的命中项，先保存题录和来源，再尝试获取公开 PDF。获取失败可凭论文编号再次尝试。
- 扩词与筛选先调用 `POST /search/preview`，返回一次性 `preview_id`、输入和输出估算、总量及 `requires_confirmation`。10 分钟内携原参数和编号调用 `POST /search/expand` 或 `POST /search/screen`，需确认时传 `confirmed=true`。范围、偏好或模型版本变化后重新预览。已经消费的预览不得重放。
- 连接测试与实际执行通过 `X-Model-Key` 临时传密钥，登录会话仍使用 Bearer JWT。上游限流映射为 `502 RATE_LIMIT`，参数拒绝为 `502 MODEL_PARAMETERS`，输出截断为 `502 OUTPUT_TRUNCATED`。检索预览不需要密钥，当前没有金额报价。
- 单篇总结、选段问答与全文问答使用 `reader` 角色绑定的模型（未绑定时使用主模型），密钥只随请求进入执行线程内存，不入库、不写入日志；模型调用计入 `model_call`（operation 为 `summary` 或 `ask`）。单篇总结按 PRD 默认直接执行，不弹费用确认；`X-Model-Key` 缺失或格式非法返回 422 `MODEL_LOCKED`。
- 单篇总结复用已有解析结果；未解析时在取得 MinerU 外传授权（`approve_parse=true` 或已记住的授权）后创建内部解析批次并返回 `operation_id`，解析完成后自动继续。`GET /versions/{id}/summary` 返回 `summary`、`active`、`latest`；`GET /operations/{id}` 返回 `state`、`parse.state`、`error_code`、`error`。取消后不再发起后续模型调用；服务重启后若操作停在 `ready`，前端调用 `/authorize-models` 携原模型配置版本继续；`INTERRUPTED`、`OUTCOME_UNKNOWN`、`TIMEOUT` 等结果未知的失败需要 `confirm_risk=true` 才能重试。
- 选段问答只把 `selection.text` 发送给模型，不发送全文、不触发向量化；全文问答（`mode=fulltext`）不要求选段，读取当前版本已解析的全文，按现有分块上限逐块调用模型（每块只看到本块原文），合并各块回答后回填证据；不创建向量索引。未解析时返回 409 `PARSE_REQUIRED`，解析中返回 409 `PARSE_PENDING`，正文超过分块上限返回 409 `TOO_LONG`。模型给出的编号只能来自本次实际提供的证据，无效编号替换为“待补证据”；服务端回填页码、段落序号、字符区间、原句与解析坐标，全文问答的证据编号只允许来自各分块回答中出现过的段落。手动向量化、Milvus 混合召回与索引就绪后的全文检索仍按 3.5/3.6 规划推进；开发版全文问答先读取已解析全文，后续可升级为检索式实现。

## 1 通用契约

对外前缀 /api/v1，JSON 使用 snake_case，时间为 UTC。身份来自服务端校验过的 JWT 与会话，忽略客户端声称的 owner_id。列表返回 items、next_cursor。创建返回 201，后台提交返回 202 和 job_id，更新冲突返回 409。错误统一为 code、message、request_id、details，禁止透传上游响应正文或签名链接。

翻译使用下方专用接口，以一次性预览和原件段落范围防重。向量化、对比、创新优化、整篇生成计划共用 POST /jobs。用户端与助手提交同一操作时传相同 Idempotency-Key。同账号同键同载荷返回原记录，载荷不同返回 409。独立解析属于内部步骤，单篇总结等短操作若等待解析，返回 operation_id，由 GET /operations/{id} 查询，不增加任务中心条目。

## 2 接口矩阵

以下路径中的 {id} 指紧邻资源的编号，竖线表示可选动作。所有嵌套资源均校验父子关系。

| 方法及相对路径 | 输入 → 输出 |
|---|---|
| POST /auth/register、/auth/login、/auth/logout | 用户名、密码、注册确认密码或当前会话 → 账号或会话结果 |
| GET、PATCH /me；POST /me/password | 个人资料、昵称、密码。MinerU 授权偏好见上方 3.2 接口 |
| GET、POST /models；PATCH、DELETE /models/{id}；POST /models/{id}/test；PUT /models/settings | 配置版本、测试状态、主配置与角色偏好、费用模式和阈值 |
| POST /jobs/{id}/authorize-models | 当前任务需要的配置版本及临时密钥 → 授权状态，不回显凭据 |
| PUT /agent-bindings/{role} | profile_id 或 null → 生效配置来源 |
| GET、POST /projects；PUT /projects/{id}/papers/{paper_id} | 课题信息或关联 → 课题、论文关联 |
| GET /projects/{id}/papers、/papers/{id}/versions | 课题或论文编号 → 归属校验后的论文或版本列表 |
| PATCH /papers/{id} | 补录题名、作者、年份、DOI 等 → 更新后的题录，标识冲突返回 409 |
| POST /projects/{id}/materials；PATCH /materials/{id} | 文本或 multipart 文件、说明、表头和单位 → 材料版本与预览 |
| POST /materials/{id}/parse | revision、mode（local 或 mineru）、外传时必传单次 approval_id → 解析结果或 operation_id |
| GET /operations/{id} | 校验归属后返回短操作状态、结果引用或脱敏失败原因 |
| POST /operations/{id}/cancel、/operations/{id}/authorize-models | 取消仅解绑本操作，重新授权需匹配原输入和模型版本，已取消操作不可恢复 |
| GET /versions/{id}/translation/visuals/{index} | 仅原件所属账号读取图表或参考文献原页裁剪，返回 JPEG |
| GET /versions/{id}/translation | 获取简体中文译文、段落编号、章节、原页及进度 |
| POST /versions/{id}/translation/preview | first、last（从 1 开始，含首尾）、profile_id、revision，可选 context_limit（默认 65536）、output_limit（默认 32768）→ 10 分钟一次性预览、调用次数、用量估算与风险 |
| POST /versions/{id}/translation | 沿用预览的范围、配置和预算，追加 preview_id、confirmed 和 X-Model-Key 请求头 → 202 任务编号。全文进入任务中心，选段和章节在阅读页跟踪 |
| POST /search、/search/save、/search/preview、/search/expand、/search/screen | 条件检索、收藏、预览、扩词或筛选。标题摘要语义排序待第三阶段接入 |
| GET、POST /papers；POST /papers/{id}/versions、/papers/{id}/fetch | 题录、本地 PDF 或已验证来源编号 → 收藏及文件状态 |
| GET /versions/{id}/file；GET /evidence/{id} | 文件版本或证据编号 → PDF 字节流或页码、原文区间 |
| POST /versions/{id}/ask、/versions/{id}/summary | 选段或全文模式、问题、目标语言 → 答复和证据或短操作编号 |
| POST /library/search；GET /versions/{id}/translation/pdf | 查询和选定范围 → 已建索引片段；可选 first、last → 纯译文 PDF，未完成返回 409 |
| POST /projects/{id}/ideas；GET /analyses/{id}、/ideas/{id} | 选择来源与研究问题 → 候选方向；查询结果及证据 |
| POST /projects/{id}/manuscripts；POST /manuscripts/{id}/outline、/manuscripts/{id}/outline/confirm | 类型、语言、材料或大纲版本 → 文稿及大纲状态 |
| POST /manuscripts/{id}/chapters/{chapter_id}/regenerate | lock_version、确认记录 → 预览编号和差异或短操作编号，生成期间遵守整稿锁 |
| POST /manuscripts/{id}/chapters/{chapter_id}/apply | preview_id、lock_version、确认记录 → 事务内备份并替换该章和引用，冲突保留预览并返回 409 |
| GET、PATCH /manuscripts/{id}；POST /manuscripts/{id}/citations/suggest | 带 If-Match 的文档变更或选句与范围 → 最新版本或证据建议 |
| GET、POST /manuscripts/{id}/revisions；POST /revisions/{id}/restore | 命名快照或确认编号 → 历史列表或恢复后的新版本 |
| POST /manuscripts/{id}/export | revision_id 或草稿版本、format、style → 下载流 |
| GET、POST /projects/{id}/conversations；POST /conversations/{id}/messages | 当前会话消息 → SSE 事件流 |
| PATCH /conversations/{id}；GET /conversations/{id}/messages | 标题或 before_seq、limit → 新标题或当前会话历史页及下一游标 |
| POST /previews；POST /approvals/{id}/decision | 操作参数 → 估算和待确认事项；接受或拒绝 → 绑定范围的确认记录 |
| GET、POST /jobs；GET /jobs/{id}；POST /jobs/{id}/{action} | action 取 cancel、retry、continue、read → 状态、当前步骤、结果引用 |
| GET /admin/overview、/admin/users、/admin/jobs、/admin/audit | 基础统计及脱敏列表 |
| PATCH /admin/users/{id}/status；POST /admin/jobs/{id}/cancel | 状态、原因 → 审计编号与结果 |
| POST /admin/inspections；POST /admin/inspections/{id}/confirm、/admin/inspections/{id}/close | 目标、范围、事由 → 待确认或带 expires_at 的已生效核查记录 |
| GET /admin/inspections/{id}/resources/{ref} | 已确认范围内资料 → 只读内容 |
| GET /me/storage | 空间占用、上限和分页原件明细，重复关联仅计一次 |
| GET、PATCH /admin/limits | 统一容量、账号向量化并发、配置版本 → 生效值与版本，更新返回审计编号 |

## 3 提交示例与失败语义

以下为后续 `POST /jobs` 的对比任务示例，请求头另传 `Idempotency-Key`。第三阶段先接入 `translate` 和 `index`。任务列表和详情须返回当前步骤、已完成量与总量，无法确定总量时只展示步骤，不虚构百分比。首轮由任务中心轮询详情，刷新后按原编号读取。

```json
{
  "kind": "compare",
  "project_id": "11111111-1111-4111-8111-111111111111",
  "version_ids": ["22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333"],
  "dimensions": ["方法", "主要结果"],
  "approval_ids": []
}
```

示例仅在外传与费用均无需再次确认时可直接执行。服务端重新计算范围，缺确认返回 409 CONFIRMATION_REQUIRED 及 preview_id。确认记录绑定账号、操作、材料版本、模型配置版本和输入摘要，修改范围后重新预览。长期 MinerU 授权只适用于论文解析。

任务参数按 kind 互斥。index 需要 version_id 和用户主动操作，translate 增加 target_language，compare 需要 2～20 个属于不同 paper_id 的全文版本，refine 需要所选 idea_id，write 需要 manuscript_id、已确认 outline_revision 和 auto 或 chapter 模式。continue 携带当前章节版本，禁止跳章。

状态转换为 queued → running → succeeded、failed 或 waiting。waiting 经确认后回到 queued。queued、running、waiting 均可取消，failed 仅用户重试后回到 queued。SSE 使用 current_step、delta、confirmation、result、error，长任务断线后按 job_id 回查，禁止以重发消息恢复进度。

401 会话失效，403 权限不足，404 资源不存在或对调用者不可见，409 状态冲突（如 PARSE_REQUIRED、PARSE_PENDING、TOO_LONG、BUSY、VERSION_CONFLICT 等），413 文件超限，422 输入不合法，429 上游限流，503 依赖不可用。配额不足单独返回 QUOTA_EXCEEDED，保留题录。

## 4 状态与写入补充

- waiting 返回 wait_reason。parse_ready_pending 在解析结束后自动入队，user_confirmation 由用户继续。取消后均不得唤醒。中断任务 retry 需确认结果可能丢失和重复计费风险，重复提交同一次重试不得重复入队。
- 对比部分成功返回 partial_success、成功篇数及失败版本列表。允许对此状态或 failed 提交 retry，单篇补跑传 scope=papers 和非空失败版本子集。全部失败记 failed。仅重跑选中失败项，成功达到两篇才重新汇总，汇总自身失败且至少两篇成功时可传 scope=summary 单独重试，禁止传版本列表，保留已有单篇结果。沿用费用预览与确认。
- 文稿读取返回 is_generating 和关联任务编号。占用期间修改、恢复或并行生成返回 409 MANUSCRIPT_GENERATING。排队后若实际开工时版本已变化，转等待重新确认，不覆盖新内容。
- 修改配额仅限管理员，版本不符返回 409。降额后保留已存文件和运行任务，新写入及调度按新值判断。

- 需要付费模型的任务提交后返回 job_id 和待授权配置列表，客户端自动为已保存 API Key 的配置办理授权。缺密钥使用 waiting / model_unlock，保留原等待原因。授权操作不能替代费用确认、章节确认或中断重试。短请求与授权接口通过专用敏感请求头临时传递密钥，不参与持久化、幂等摘要、错误回显或访问日志。

- 账号禁用时撤销全部会话和内存授权，重新启用后须登录。核查每次读取都校验范围、关闭状态和服务端到期时间。到期返回 403 INSPECTION_EXPIRED，重新申请并确认后才可继续。
- 后台等待用户或凭据闲置满 30 分钟转 model_unlock，保留原等待原因。执行中不受关闭页面影响。状态轮询不会续期。扫描材料外传必须按所属课题与版本核对专用审批，缺少时返回 409 CONFIRMATION_REQUIRED。
