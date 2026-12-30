<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { ElDialog } from "element-plus"
import { MessageSquareText } from "lucide-vue-next"
import { errorText, useLibrary } from "../app/data"
import { hasKey, readSettings, withModel, type Profile } from "../app/models"
import CitedText from "./CitedText.vue"
import EvidenceList from "./EvidenceList.vue"
import { evidenceFor, type Evidence } from "./reading"

type Selection = { text: string; page_no: number | null }
type Mode = "selection" | "fulltext"
type Answer = {
  answer: string
  sufficient: boolean
  mode: string
  language: string
  evidence: Evidence[]
}
const props = defineProps<{
  version: string
  selection: Selection | null
}>()
const emit = defineEmits<{ jump: [page: number, box: number[] | null] }>()
const user = useLibrary().user!.id
const path = "/versions/" + props.version + "/ask"
const show = ref(false),
  busy = ref(false),
  error = ref("")
const mode = ref<Mode>("fulltext")
const current = ref<Selection | null>(null),
  result = ref<Answer | null>(null)
const question = ref(""),
  model = ref<Profile>()
const modelLoaded = ref(false)
// 关闭或重新打开问答后，丢弃上一次未完成请求的结果，避免模式与答案错配。
let epoch = 0
const refs = computed(
  () => result.value?.evidence.map((item) => item.ref) || [],
)
const hasCitation = computed(
  () => !!result.value && /\[\d+\]/.test(result.value.answer),
)
async function loadModel() {
  try {
    const settings = await readSettings(user)
    model.value = settings.items.find(
      (item) =>
        item.id === (settings.bindings.reader || settings.main_profile_id),
    )
  } catch (e) {
    error.value = errorText(e)
  } finally {
    modelLoaded.value = true
  }
}
function open(initial: Mode = "fulltext") {
  epoch += 1
  mode.value = initial
  current.value = props.selection ? { ...props.selection } : null
  result.value = null
  error.value = ""
  show.value = true
  modelLoaded.value = false
  void loadModel()
}
defineExpose({ open })
watch(mode, () => {
  result.value = null
  error.value = ""
})
async function ask() {
  const profile = model.value
  const scope = mode.value
  const selection = current.value
  if (!profile || busy.value) return
  if (!hasKey(user, profile)) {
    error.value = "请先在模型设置中为阅读模型填写 API Key"
    return
  }
  if (scope === "selection" && !selection) {
    error.value = "请先在原文中选中一段文字"
    return
  }
  const text = question.value.trim()
  if (!text) {
    error.value = "请输入问题"
    return
  }
  busy.value = true
  error.value = ""
  result.value = null
  const at = ++epoch
  try {
    const payload: Record<string, unknown> = {
      profile_id: profile.id,
      revision: profile.revision,
      mode: scope,
      question: text,
      language: "zh",
    }
    if (scope === "selection" && selection) {
      payload.selection = {
        text: selection.text,
        page_no: selection.page_no,
      }
    }
    const answer = await withModel<Answer>(
      user,
      profile,
      path,
      payload,
      scope === "fulltext" ? 600000 : 200000,
    )
    if (at === epoch) result.value = answer
  } catch (e) {
    if (at === epoch) error.value = errorText(e)
  } finally {
    busy.value = false
  }
}
function jumpEvent(evidence: Evidence) {
  if (!evidence.page_no) {
    error.value = "该证据缺少页码定位，请直接在原文中查找。"
    return
  }
  show.value = false
  emit("jump", evidence.page_no, evidence.bbox)
}
function cite(ref: number) {
  const evidence = evidenceFor(result.value?.evidence || [], ref)
  if (evidence) jumpEvent(evidence)
}
function jump(page: number, box: number[] | null) {
  show.value = false
  emit("jump", page, box)
}
</script>
<template>
  <button class="reading-entry" @click="open()">
    <MessageSquareText :size="16" />问答
  </button>
  <ElDialog
    v-model="show"
    append-to-body
    title="问答"
    width="min(640px,94vw)"
    class="qa-panel"
  >
    <section class="panel" data-qa-panel>
      <div class="modes" role="tablist" aria-label="问答范围">
        <button
          type="button"
          role="tab"
          :aria-selected="mode === 'selection'"
          :class="{ active: mode === 'selection' }"
          :disabled="busy"
          @click="mode = 'selection'"
        >
          选段问答
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="mode === 'fulltext'"
          :class="{ active: mode === 'fulltext' }"
          :disabled="busy"
          @click="mode = 'fulltext'"
        >
          全文问答
        </button>
      </div>
      <p class="badge" :class="{ full: mode === 'fulltext' }">
        {{ mode === "fulltext" ? "依据已解析全文" : "仅依据选段" }}
      </p>
      <template v-if="mode === 'selection'">
        <template v-if="current">
          <div class="quote" aria-label="已选原文">{{ current.text }}</div>
          <p class="page">
            {{
              current.page_no
                ? "选段起始页：第 " + current.page_no + " 页"
                : "未识别到选段页码，仍可基于选段回答"
            }}
          </p>
        </template>
        <p v-else class="hint">
          还没有选段。请关闭本窗口，在原文中拖选一段可复制的文字（松开鼠标后可点“就所选内容提问”），再回来提问。
        </p>
      </template>
      <p v-else class="hint">
        将读取当前版本已解析的全文来回答，不需要在原文中选段。
      </p>
      <label class="question"
        >问题
        <textarea
          v-model="question"
          rows="3"
          maxlength="1000"
          :placeholder="
            mode === 'fulltext'
              ? '例如：这篇论文用了哪些数据集？主要结论是什么？'
              : '例如：这段方法使用了哪些数据集？'
          "
          :disabled="busy || (mode === 'selection' && !current)"
        ></textarea>
      </label>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="model && !hasKey(user, model)" class="hint">
        请先在模型设置中为阅读模型填写 API Key。
      </p>
      <p v-else-if="!model && modelLoaded && !error" class="hint">
        尚未配置阅读模型，请先在模型设置中选择主模型或阅读角色模型。
      </p>
      <p v-else-if="!model && !error" class="hint">正在读取模型设置…</p>
      <div class="actions">
        <button
          class="primary"
          :disabled="
            busy ||
            !question.trim() ||
            !model ||
            !hasKey(user, model) ||
            (mode === 'selection' && !current)
          "
          @click="ask"
        >
          {{
            busy
              ? mode === "fulltext"
                ? "正在通读全文并回答…"
                : "正在仅依据选段回答…"
              : "提问"
          }}
        </button>
      </div>
      <p v-if="mode === 'fulltext'" class="hint">
        全文问答会读取当前版本已解析的全文，可能分多次调用模型，耗时和费用高于选段问答；不会创建向量索引。论文尚未解析时，请先点击阅读器顶部的「解析」。
      </p>
      <p v-else class="hint">
        回答只使用你选择的原文片段，不读取论文其他部分，也不会触发向量化或上传全文。
      </p>
      <article v-if="result" class="result" aria-label="回答结果">
        <p v-if="!result.sufficient" class="warn" role="status">
          {{
            mode === "fulltext"
              ? "未能在论文全文中找到足以回答该问题的依据。请换一种问法，或选中相关段落后切换到选段问答。"
              : "选段未提供足够依据，请补选相关段落后再问，或切换到全文问答。"
          }}
        </p>
        <p class="answer">
          <CitedText :text="result.answer" :refs="refs" @cite="cite" />
        </p>
        <p v-if="!hasCitation" class="hint">
          {{
            mode === "fulltext"
              ? "回答未标注原文编号，请核对原文。"
              : "回答未标注选段编号，请核对原文。"
          }}
        </p>
        <template v-if="result.evidence.length">
          <h4>{{ mode === "fulltext" ? "原文证据" : "依据选段" }}</h4>
          <EvidenceList :evidence="result.evidence" @jump="jump" />
        </template>
        <p class="hint">
          {{
            mode === "fulltext"
              ? "全文问答依据当前版本已解析的全文回答。"
              : "仅依据选段回答，未使用论文其他部分。"
          }}
        </p>
      </article>
    </section>
    <template #footer>
      <div class="footer">
        <button @click="show = false">关闭</button>
      </div>
    </template>
  </ElDialog>
</template>
<style scoped>
.panel {
  display: grid;
  gap: 12px;
  min-width: 0;
}
.reading-entry {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
  height: 34px;
  padding: 0 12px;
  border: 1px solid #d8dfde;
  border-radius: 8px;
  background: white;
  color: #34484d;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
}
.reading-entry:hover {
  color: var(--pine);
  border-color: var(--pine);
}
.modes {
  display: inline-grid;
  grid-auto-flow: column;
  gap: 3px;
  justify-self: start;
  max-width: 100%;
  padding: 3px;
  border-radius: 9px;
  background: #edf5f2;
}
.modes button {
  padding: 6px 12px;
  border-radius: 7px;
  color: #48605f;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
}
.modes button.active {
  background: white;
  color: var(--pine);
  box-shadow: 0 1px 4px #123f3c1a;
}
.modes button:disabled {
  opacity: 0.6;
  cursor: default;
}
.badge {
  justify-self: start;
  padding: 3px 9px;
  border-radius: 999px;
  background: #e3f2ee;
  color: #0e6658;
  font-size: 12px;
  font-weight: 600;
}
.badge.full {
  background: #e8eefb;
  color: #31518f;
}
.quote {
  max-height: 190px;
  overflow: auto;
  padding: 10px 12px;
  border-left: 3px solid #7eb9ab;
  border-radius: 0 8px 8px 0;
  background: #f5f9f8;
  line-height: 1.7;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.page,
.hint {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.question {
  display: grid;
  gap: 6px;
  color: #34444b;
}
.question textarea {
  width: 100%;
  min-height: 82px;
  padding: 10px;
  border: 1px solid #d5dfdc;
  border-radius: 8px;
  resize: vertical;
  line-height: 1.6;
}
.actions {
  display: flex;
  justify-content: flex-end;
}
.result {
  display: grid;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}
.answer {
  line-height: 1.85;
  overflow-wrap: anywhere;
}
.result h4 {
  font-size: 13px;
  font-weight: 600;
  color: #33484e;
  margin-top: 6px;
}
.warn {
  padding: 9px 12px;
  border-radius: 8px;
  background: #fff4e2;
  color: #86541a;
  font-size: 13px;
  line-height: 1.65;
}
.footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}
.footer button {
  min-height: 36px;
  padding: 0 12px;
}
</style>
