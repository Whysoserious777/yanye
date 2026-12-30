<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount, watch } from "vue"
import { LoaderCircle, Check, FileText } from "lucide-vue-next"
import { ElDialog, ElMessage } from "element-plus"
import { api, errorText } from "../app/data"
const props = defineProps<{ version: string; refresh?: number }>()
const emit = defineEmits<{ ready: [] }>()
type Result = {
  state: string
  error: string | null
  remembered: boolean
  filename: string
}
const consent = ref(false),
  sending = ref(false)
const result = ref<Result>(),
  error = ref(""),
  busy = ref(false),
  remember = ref(false)
const route = "/versions/" + props.version + "/parse"
const active = computed(
  () =>
    sending.value ||
    ["queued", "uploading", "polling"].includes(result.value?.state || ""),
)
const ready = computed(() => result.value?.state === "ready")
const issues: Record<string, string> = {
  MINERU_NOT_CONFIGURED: "部署端尚未配置 MinerU Token，请联系管理员。",
  NO_TEXT: "未提取到正文，请尝试上传文字版 PDF。",
  PARSE_FAILED: "MinerU 解析失败，原件仍可阅读。",
  RATE_LIMIT: "解析服务限流，请稍后再试。",
  INVALID_ENDPOINT: "文件服务地址未通过安全校验。",
  OUTCOME_UNKNOWN: "上次提交结果未知，继续前请确认风险。",
  INTERRUPTED: "上次解析中断，请确认后继续。",
}
const risk = computed(() =>
  ["OUTCOME_UNKNOWN", "INTERRUPTED"].includes(result.value?.error || ""),
)
let timer: number | undefined,
  disposed = false,
  failures = 0
let pending: { key: string; body: string } | undefined
function backoff() {
  failures = Math.min(failures + 1, 3)
  return 2500 * 2 ** (failures - 1)
}
async function load() {
  window.clearTimeout(timer)
  busy.value = true
  try {
    const { data } = await api.get<Result>(route, {
      params: { status_only: true },
    })
    if (disposed) return
    if (data.error && data.error !== result.value?.error)
      ElMessage.warning(issues[data.error] || "解析暂时不可用，请稍后重试。")
    result.value = data
    if (data.state === "ready") emit("ready")
    error.value = ""
    failures = 0
    if (["queued", "uploading", "polling"].includes(data.state))
      timer = window.setTimeout(load, 2200)
  } catch (e) {
    error.value = errorText(e)
    // 单次状态读取失败后继续重试，避免后台解析仍在进行而界面停止更新。
    if (!disposed) timer = window.setTimeout(load, backoff())
  } finally {
    busy.value = false
  }
}
async function parse() {
  if (busy.value || !result.value) return
  if (
    risk.value &&
    !window.confirm("上次处理结果未知，继续可能产生重复费用。确认继续吗？")
  )
    return
  consent.value = false
  busy.value = true
  sending.value = true
  try {
    const body = {
      approve: !result.value.remembered,
      remember: !result.value.remembered && remember.value,
      confirm_risk: risk.value,
    }
    const signature = JSON.stringify(body)
    const reused = pending?.body === signature ? pending : undefined
    pending = reused ?? { key: crypto.randomUUID(), body: signature }
    await api.post(route, body, {
      headers: { "Idempotency-Key": pending.key },
    })
    pending = undefined
    if (!disposed) await load()
  } catch (e) {
    if (!disposed) {
      ElMessage.error(errorText(e))
      await load()
    }
  } finally {
    busy.value = false
    sending.value = false
  }
}
function click() {
  if (error.value || !result.value) return load()
  if (!result.value.remembered) consent.value = true
  else void parse()
}
onMounted(() => load())
watch(
  () => props.refresh,
  () => {
    if (!disposed) void load()
  },
)
onBeforeUnmount(() => {
  disposed = true
  window.clearTimeout(timer)
})
</script>
<template>
  <button
    class="parse"
    :class="{ done: ready }"
    :disabled="busy || (!error && (active || ready))"
    aria-live="polite"
    :title="error || undefined"
    @click="click"
  >
    <Check v-if="ready" :size="16" /><LoaderCircle
      v-else-if="active && !error"
      class="spin"
      :size="16"
    /><FileText v-else :size="16" />
    {{
      error
        ? "刷新状态"
        : ready
          ? "解析完成"
          : active
            ? "正在解析"
            : result?.error
              ? "重新解析"
              : "解析"
    }}
  </button>
  <ElDialog
    v-model="consent"
    append-to-body
    title="确认解析论文"
    width="min(420px,92vw)"
  >
    <p class="filename">{{ result?.filename }}</p>
    <p>
      将完整 PDF 发送给 MinerU
      在线解析，使用平台额度。关闭阅读器后任务会继续运行。
    </p>
    <label
      ><input type="checkbox" v-model="remember" />
      记住对今后论文解析的授权</label
    >
    <template #footer>
      <button @click="consent = false">暂不解析</button>
      <button class="primary" :disabled="busy" @click="parse">
        同意并解析
      </button>
    </template>
  </ElDialog>
</template>
<style scoped>
button.parse {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  background: #086a58;
  color: white;
  padding: 0 14px;
  height: 34px;
  border-radius: 8px;
  white-space: nowrap;
  font-size: 14px;
  font-weight: 600;
  flex: none;
}
.parse:enabled:hover {
  background: #065445;
}
.parse:disabled {
  opacity: 1;
  cursor: default;
}
.parse.done {
  color: #075e49;
  background: #d7f4e7;
}
.filename {
  overflow-wrap: anywhere;
  font-weight: 600;
  margin-bottom: 10px;
}
label {
  display: block;
  margin-top: 16px;
}
.primary {
  margin-left: 12px;
}
@media (prefers-reduced-motion: no-preference) {
  .spin {
    animation: turn 1s linear infinite;
  }
}
@keyframes turn {
  to {
    transform: rotate(360deg);
  }
}
</style>
