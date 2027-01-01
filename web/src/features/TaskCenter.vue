<script setup lang="ts">
import { ref, watch, onBeforeUnmount } from "vue"
import { ChevronDown, ListChecks, Play, RefreshCw } from "lucide-vue-next"
import Translation from "./Translation.vue"
import { ElMessage } from "element-plus"
import { api, errorText } from "../app/data"

const props = defineProps<{ active: boolean }>()
const emit = defineEmits<{ unread: [number] }>()
const scenarios = {
  success: "正常完成",
  confirm: "等待确认",
  fail: "步骤失败",
  unknown: "结果未知",
}
const states = {
  partial_success: "部分成功",
  queued: "排队中",
  pending: "未开始",
  running: "执行中",
  failed: "失败",
  waiting: "待确认",
  cancelled: "已取消",
  succeeded: "已完成",
}
type Job = {
  manuscript_id?: string
  project_id?: string
  id: string
  version_id?: string
  kind: string
  scenario: keyof typeof scenarios
  attempt: number
  state: keyof typeof states
  cancel_reason?: string
  unread: boolean
  risk: boolean
  error_code: string | null
  created_at: string
  completed: number
  total: number
  steps?: { index: number; state: keyof typeof states }[]
}
const scenario = ref<keyof typeof scenarios>("success")
const rows = ref<Job[]>([]),
  selected = ref(""),
  detail = ref<Job>(),
  busy = ref(false),
  loaded = ref(false),
  problem = ref("")
// 游标按后端返回值原样使用；previous 保存已访问页，避免假设固定页大小。
const current = ref<string | null>(null),
  previous = ref<(string | null)[]>([]),
  next = ref<string | null>(null)
let timer: number | undefined,
  generation = 0,
  disposed = false,
  anchor = ""
let pending: { scenario: string; key: string } | undefined
function stop() {
  generation++
  window.clearTimeout(timer)
}
async function refresh() {
  if (disposed) return
  stop()
  const request = generation
  try {
    const { data } = await api.get<{
      items: Job[]
      unread_count: number
      next_cursor: string | null
    }>("/jobs", {
      params: { limit: props.active ? 20 : 1, cursor: current.value ?? 0 },
    })
    if (request !== generation) return
    emit("unread", data.unread_count)
    if (props.active) {
      const first = data.items[0]?.id ?? ""
      if (current.value !== null && anchor && first !== anchor) {
        // 顶部新增任务会让偏移页错位；回到第一页重新读取，避免重复或漏项。
        current.value = null
        previous.value = []
        anchor = ""
        selected.value = ""
        return void refresh()
      }
      rows.value = data.items
      next.value = data.next_cursor
      anchor = current.value === null ? "" : first
      loaded.value = true
      if (selected.value) {
        const response = await api.get<Job>("/jobs/" + selected.value)
        if (request !== generation) return
        detail.value = response.data
        if (detail.value.unread) {
          await api.post("/jobs/" + selected.value + "/read", {
            attempt: detail.value.attempt,
          })
          if (request === generation) return void refresh()
        }
      }
    }
    problem.value = ""
  } catch (error) {
    if (request === generation) problem.value = errorText(error)
  } finally {
    if (request === generation)
      timer = window.setTimeout(refresh, props.active ? 1800 : 15000)
  }
}
watch(
  () => props.active,
  () => {
    if (!props.active) selected.value = ""
    void refresh()
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  disposed = true
  stop()
})
function page(direction: "back" | "next") {
  if (direction === "back") {
    if (!previous.value.length) return
    current.value = previous.value.pop() ?? null
  } else {
    if (!next.value) return
    previous.value.push(current.value)
    current.value = next.value
  }
  anchor = ""
  selected.value = ""
  void refresh()
}
async function read(job: Job) {
  if (!job.unread) return
  try {
    await api.post("/jobs/" + job.id + "/read", {
      attempt: job.attempt,
    })
    void refresh()
  } catch (error) {
    problem.value = errorText(error)
  }
}
function toggle(id: string) {
  selected.value = selected.value === id ? "" : id
  detail.value = undefined
  void refresh()
}
async function perform(job?: Job, action = "") {
  if (busy.value) return
  if (
    action === "cancel" &&
    !window.confirm("要取消任务吗？已完成步骤会保留，已发出的请求仍可能计费。")
  )
    return
  if (
    job?.risk &&
    !window.confirm(
      "上次结果未知，重试可能重复计费。本次为模拟任务，不会产生费用。确认重试吗？",
    )
  )
    return
  busy.value = true
  stop()
  try {
    if (job) {
      await api.post("/jobs/" + job.id + "/" + action, {
        attempt: job.attempt,
        confirm_risk: job.risk,
      })
    } else {
      if (pending?.scenario !== scenario.value)
        pending = { scenario: scenario.value, key: crypto.randomUUID() }
      await api.post(
        "/jobs",
        { kind: "mock", scenario: scenario.value },
        { headers: { "Idempotency-Key": pending.key } },
      )
      pending = undefined
      current.value = null
      previous.value = []
      anchor = ""
      selected.value = ""
    }
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    busy.value = false
    void refresh()
  }
}
</script>

<template>
  <main v-if="active" class="tasks">
    <section class="heading">
      <div>
        <h1>任务中心</h1>
        <p>关闭页面后任务仍会继续。模拟任务不会上传论文或产生费用。</p>
      </div>
      <div class="controls">
        <select v-model="scenario" :disabled="busy" aria-label="模拟场景">
          <option v-for="(label, key) in scenarios" :key="key" :value="key">
            {{ label }}
          </option>
        </select>
        <button class="primary" :disabled="busy" @click="perform()">
          <Play />运行模拟任务
        </button>
      </div>
    </section>
    <div class="bar">
      <strong>任务记录</strong
      ><button class="controls" :disabled="busy" @click="refresh">
        <RefreshCw />刷新
      </button>
    </div>
    <p v-if="problem" role="alert" class="failed">
      {{ problem }}，正在自动重试。
    </p>
    <div v-else-if="!rows.length" class="blank">
      <ListChecks /><strong>{{
        loaded ? "还没有任务" : "正在读取任务…"
      }}</strong>
      <p v-if="loaded">选择一种模拟场景，试试后台运行和进度恢复。</p>
    </div>
    <article v-for="job in rows" :key="job.id">
      <div class="entry">
        <button
          class="title"
          :aria-expanded="selected === job.id"
          @click="toggle(job.id)"
        >
          <ChevronDown :class="{ open: selected === job.id }" />
          <span
            ><strong
              ><i v-if="job.unread" aria-label="未读" />{{
                job.kind === "write" ? "正文生成 · " + (String(job.scenario)==="auto"?"全自动":"逐章确认") : job.kind === "compare" ? "文献对比 · " + job.scenario
                : job.kind === "refine" ? "创新探索 · " + job.scenario
                : job.kind === "translate"
                  ? "全文翻译 · " + job.scenario
                  : job.kind === "index"
                    ? "准备全文检索 · " + job.scenario
                  : job.kind === "parse"
                    ? "论文解析 · " + job.scenario
                    : "模拟任务 · " + scenarios[job.scenario]
              }}</strong
            >
            <small>{{
              new Date(job.created_at).toLocaleString("zh-CN")
            }}</small></span
          >
        </button>
        <div class="meter">
          <span :class="job.state">{{ job.cancel_reason?.startsWith('admin') ? '管理员已取消' : states[job.state] }}</span><progress
            :value="job.completed"
            :max="job.total"
            aria-label="任务进度"
          />{{ job.completed }} / {{ job.total }}
        </div>
        <div class="controls actions">
          <button v-if="job.project_id" @click="$router.push('/projects/'+job.project_id+(job.kind==='write'?'/writing?draft='+job.manuscript_id:'/compare?job='+job.id))">查看结果</button>
          <button
            v-if="job.state === 'waiting' && job.kind !== 'refine' && job.kind !== 'write'"
            :disabled="busy"
            @click="perform(job, 'continue')"
          >
            继续
          </button>
          <button
            v-if="job.state === 'failed' && (job.kind === 'mock' || (job.kind === 'index' && job.completed > 0))"
            :disabled="busy"
            @click="perform(job, 'retry')"
          >
            重试
          </button>
          <button
            v-if="['queued', 'running', 'waiting'].includes(job.state) && !(job.kind === 'refine' && job.state === 'waiting')"
            :disabled="busy"
            @click="perform(job, 'cancel')"
          >
            取消
          </button>
          <Translation
            v-if="job.version_id"
            :version="job.version_id"
            from-task
            @opened="read(job)"
          />
          <button @click="toggle(job.id)">
            {{ selected === job.id ? "收起" : "详情" }}
          </button>
        </div>
      </div>
      <p v-if="job.error_code === 'MOCK_FAILED'" class="failed">
        模拟处理失败，重试将从第 2 步继续。
      </p>
      <p v-if="job.kind === 'index' && job.state === 'failed'" class="failed">
        {{ job.completed ? "全文检索准备失败，请稍后重试，已完成的进度会保留。" : "解析未完成，请在原文阅读页重试解析。" }}
      </p>
      <p v-if="job.kind === 'parse' && job.state === 'failed'" class="failed">
        解析未完成，请在对应论文的原文阅读页查看原因并重试。
      </p>
      <p v-if="job.risk" class="failed">
        {{
          job.error_code === "INTERRUPTED"
            ? "后台执行中断，结果未知"
            : "上次执行结果未知"
        }}，重试可能重复计费。
      </p>
      <div v-if="selected === job.id && detail?.id === job.id" class="steps">
        <p>任务编号 {{ job.id }} · 已执行 {{ detail.attempt }} 次</p>
        <ol>
          <li v-for="step in detail.steps" :key="step.index">
            {{
              job.kind === "write" ? "第 "+(step.index+1)+" 章" : job.kind === "compare" ? (step.index === job.total-1 ? "综合结论" : "论文 "+(step.index+1)) :
              job.kind === "refine" ? ["相似研究","AI 创新性评估","优化研究方案"][step.index] :
              (job.kind === "index"
                ? ["解析原文", "整理原文片段", "检查检索结果"]
                : job.kind === "parse"
                ? ["核对授权", "上传原件", "提取段落"]
                : ["准备材料", "模拟处理", "保存结果"])[step.index]
            }}
            <strong :class="step.state">{{ states[step.state] }}</strong>
          </li>
        </ol>
      </div>
    </article>
    <div v-if="previous.length || next" class="controls actions">
      <button :disabled="!previous.length" @click="page('back')">上一页</button
      >{{ previous.length + 1
      }}<button :disabled="!next" @click="page('next')">下一页</button>
    </div>
  </main>
</template>

<style scoped>
.tasks p,
small,
.bar button,
.meter {
  color: var(--muted);
  font-size: 13px;
}
.tasks p,
small {
  display: block;
  margin-top: 6px;
  overflow-wrap: anywhere;
}
.controls,
.title,
.meter,
.bar,
.steps ol {
  display: flex;
  align-items: center;
  gap: 12px;
}
.controls {
  flex-wrap: wrap;
}
select {
  border: 1px solid var(--line);
  padding: 9px;
  border-radius: 8px;
  background: white;
}
.bar {
  justify-content: space-between;
  margin-top: 32px;
  padding-bottom: 14px;
  border-bottom: 2px solid var(--line);
}
article {
  padding: 20px 0;
  border-bottom: 1px solid var(--line);
}
.entry {
  display: grid;
  grid-template-columns: minmax(215px, 1fr) minmax(180px, 30%) 152px;
  align-items: center;
  gap: 15px;
}
.title {
  text-align: left;
}
.open {
  transform: rotate(180deg);
}
i {
  display: inline-block;
  background: var(--pine);
  width: 7px;
  height: 7px;
  border-radius: 50%;
  margin-right: 6px;
}
.meter {
  font-variant-numeric: tabular-nums;
}
.meter span {
  min-width: 44px;
}
progress {
  width: 42%;
  height: 7px;
  accent-color: var(--pine);
}
.actions,
.running,
.succeeded {
  color: var(--pine);
}
.actions {
  justify-content: flex-end;
  font-weight: 600;
}
.actions button {
  padding: 6px 2px;
}
.tasks .failed {
  color: #ab3933;
}
.waiting {
  color: #925800;
}
.steps {
  background: #f4f8f7;
  margin-top: 14px;
  padding: 12px 20px 18px;
  border-radius: 8px;
}
.steps ol {
  margin-top: 14px;
  flex-wrap: wrap;
  gap: 20px;
}
.steps strong {
  margin-left: 8px;
}
.blank {
  display: grid;
  justify-items: center;
  padding: 80px 0;
  text-align: center;
}
.blank svg {
  color: var(--pine);
  width: 36px;
  height: 36px;
  margin-bottom: 16px;
}
@media (max-width: 1000px) {
  .entry {
    grid-template-columns: 1fr auto;
  }
  .title {
    grid-column: 1/-1;
  }
  .meter {
    gap: 6px;
  }
  .actions {
    gap: 6px;
  }
}
@media (max-width: 500px) {
  .entry {
    grid-template-columns: 1fr;
  }
  .actions {
    justify-content: flex-start;
    gap: 16px;
  }
}
</style>
