# 后端 API 接口设计

## 1 通用契约

对外前缀 /api/v1，JSON 使用 snake_case，时间为 UTC。身份来自服务端校验过的 JWT 与会话，忽略客户端声称的 owner_id。列表返回 items、next_cursor。创建返回 201，后台提交返回 202 和 job_id，更新冲突返回 409。错误统一为 code、message、request_id、details，禁止透传上游响应正文或签名链接。

向量化、翻译、对比、创新优化、整篇生成共用 POST /jobs。用户端与助手提交同一操作时传相同 Idempotency-Key。同账号同键同载荷返回原记录，载荷不同返回 409。独立解析属于内部步骤，单篇总结等短操作若等待解析，返回 operation_id，由 GET /operations/{id} 查询，不增加任务中心条目。

## 2 接口矩阵

以下路径中的 {id} 指紧邻资源的编号，竖线表示可选动作。所有嵌套资源均校验父子关系。

| 方法及相对路径 | 输入 → 输出 |
|---|---|
| POST /auth/register、/auth/login、/auth/logout | 用户名、密码、注册确认密码或当前会话 → 账号或会话结果 |
| GET、PATCH /me；POST /me/password | 主配置 main_profile_id（仅本人配置）、昵称、费用模式、阈值、MinerU 授权偏好；原密码及新密码 → 脱敏个人资料 |
| GET、POST /models；PATCH /models/{id}；POST /models/{id}/test | 服务商、地址、模型；测试时临时传入密钥 → 配置编号、版本、连通状态 |
| POST /jobs/{id}/authorize-models | 当前任务需要的配置版本及临时密钥 → 授权状态，不回显凭据 |
| PUT /agent-bindings/{role} | profile_id 或 null → 生效配置来源 |
| GET、POST /projects；PUT /projects/{id}/papers/{paper_id} | 课题信息或关联 → 课题、论文关联 |
| GET /projects/{id}/papers、/papers/{id}/versions | 课题或论文编号 → 归属校验后的论文或版本列表 |
| PATCH /papers/{id} | 补录题名、作者、年份、DOI 等 → 更新后的题录，标识冲突返回 409 |
| POST /projects/{id}/materials；PATCH /materials/{id} | 文本或 multipart 文件、说明、表头和单位 → 材料版本与预览 |
| POST /materials/{id}/parse | revision、mode（local 或 mineru）、外传时必传单次 approval_id → 解析结果或 operation_id |
| GET /operations/{id} | 校验归属后返回短操作状态、结果引用或脱敏失败原因 |
| POST /operations/{id}/cancel、/operations/{id}/authorize-models | 取消仅解绑本操作，重新授权需匹配原输入和模型版本，已取消操作不可恢复 |
| POST /versions/{id}/translate-chapter | section_id、target_language、approval_ids → 章节译文或短操作编号，仅处理指定章节 |
| POST /search、/search/screen | 模式、查询、来源、年份、排序或选定结果 → 实际条件、题录、逐源状态、筛选依据 |
| GET、POST /papers；POST /papers/{id}/versions、/papers/{id}/fetch | 题录、本地 PDF 或已验证来源编号 → 收藏及文件状态 |
| GET /versions/{id}/file；GET /evidence/{id} | 文件版本或证据编号 → PDF 字节流或页码、原文区间 |
| POST /versions/{id}/ask、/versions/{id}/summary、/versions/{id}/translate-selection | 选段或全文模式、问题、目标语言 → 答复和证据或短操作编号 |
| POST /library/search；GET /translations/{id}/pdf | 查询和选定范围 → 已建索引片段；译文编号 → 纯译文 PDF |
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

401 会话失效，403 权限不足，404 资源不存在或对调用者不可见，409 INDEX_REQUIRED 或 VERSION_CONFLICT，413 文件超限，422 输入不合法，429 上游限流，503 依赖不可用。配额不足单独返回 QUOTA_EXCEEDED，保留题录。

## 4 状态与写入补充

- waiting 返回 wait_reason。parse_ready_pending 在解析结束后自动入队，user_confirmation 由用户继续。取消后均不得唤醒。中断任务 retry 需确认结果可能丢失和重复计费风险，重复提交同一次重试不得重复入队。
- 对比部分成功返回 partial_success、成功篇数及失败版本列表。允许对此状态或 failed 提交 retry，单篇补跑传 scope=papers 和非空失败版本子集。全部失败记 failed。仅重跑选中失败项，成功达到两篇才重新汇总，汇总自身失败且至少两篇成功时可传 scope=summary 单独重试，禁止传版本列表，保留已有单篇结果。沿用费用预览与确认。
- 文稿读取返回 is_generating 和关联任务编号。占用期间修改、恢复或并行生成返回 409 MANUSCRIPT_GENERATING。排队后若实际开工时版本已变化，转等待重新确认，不覆盖新内容。
- 修改配额仅限管理员，版本不符返回 409。降额后保留已存文件和运行任务，新写入及调度按新值判断。

- 需要付费模型的任务提交后返回 job_id 和待授权配置列表，客户端自动为已解锁配置办理授权。缺密钥使用 waiting / model_unlock，保留原等待原因。授权操作不能替代费用确认、章节确认或中断重试。短请求与授权接口通过专用敏感请求头临时传递密钥，不参与持久化、幂等摘要、错误回显或访问日志。

- 账号禁用时撤销全部会话和内存授权，重新启用后须登录。核查每次读取都校验范围、关闭状态和服务端到期时间。到期返回 403 INSPECTION_EXPIRED，重新申请并确认后才可继续。
- 后台等待用户或凭据闲置满 30 分钟转 model_unlock，保留原等待原因。执行中不受浏览器自动锁定影响。状态轮询不会续期。扫描材料外传必须按所属课题与版本核对专用审批，缺少时返回 409 CONFIRMATION_REQUIRED。
