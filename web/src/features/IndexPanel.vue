<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount } from "vue"
import { Database } from "lucide-vue-next"
import { ElMessage } from "element-plus"
import { api, errorText } from "../app/data"

const props = defineProps<{ version: string }>()
const emit = defineEmits<{ parse: [] }>()
const path = "/versions/" + props.version
type Status = {
  state: string
  id: string
  completed: number
  written: number
  chunks: number
  attempt: number
}
const job = ref<Status>()
const busy = ref(false)
const active = computed(() =>
  ["queued", "running"].includes(job.value?.state || ""),
)
const label = computed(() => {
  const j = job.value
  if (j?.state === "succeeded") return "可搜索全文"
  if (j?.state === "failed") return "重试全文检索"
  if (!j || !active.value) return "恢复全文检索"
  if (!j.completed) return "等待解析"
  if (j.completed === 2) return "检查检索结果"
  return j.chunks ? "准备全文检索 " + j.written + "/" + j.chunks : "等待处理全文"
})
let timer: number | undefined,
  disposed = false
async function load() {
  window.clearTimeout(timer)
  try {
    const { data } = await api.get<Status>(path + "/index")
    if (disposed) return
    job.value = data
    if (!active.value) return
  } catch {
    if (disposed) return
  }
  timer = window.setTimeout(load, 3000)
}
async function submit() {
  if (busy.value || active.value) return
  busy.value = true
  window.clearTimeout(timer)
  try {
    const j = job.value
    if (j?.state === "failed" && j.completed) {
      await api.post("/jobs/" + j.id + "/retry", { attempt: j.attempt })
    } else {
      const { data } = await api.get(path + "/parse", {
        params: { status_only: true },
      })
      if (disposed) return
      const approve = data.state !== "ready" && !data.remembered
      if (
        approve &&
        !window.confirm(
          "恢复全文检索需要先将完整 PDF 发送到 MinerU 在线解析。是否同意本次上传？",
        )
      )
        return
      const confirm_risk = ["OUTCOME_UNKNOWN", "INTERRUPTED"].includes(
        data.error,
      )
      if (
        confirm_risk &&
        !window.confirm("上次解析结果未知，再次提交可能重复计费。确认继续吗？")
      )
        return
      await api.post(
        path + "/index",
        { approve, confirm_risk },
        { headers: { "Idempotency-Key": crypto.randomUUID() } },
      )
      emit("parse")
    }
    ElMessage.success("正在准备全文检索，可在任务中心查看进度")
  } catch (e) {
    ElMessage.error(errorText(e))
  } finally {
    if (!disposed) await load()
    busy.value = false
  }
}
onMounted(load)
onBeforeUnmount(() => {
  disposed = true
  window.clearTimeout(timer)
})
</script>
<template>
  <button
    v-if="job && ['failed', 'cancelled'].includes(job.state)"
    class="inline-flex items-center gap-1 whitespace-nowrap"
    :disabled="busy || active || job?.state === 'succeeded'"
    @click="submit"
    title="重新准备全文检索"
  >
    <Database />{{ label }}
  </button>
</template>
