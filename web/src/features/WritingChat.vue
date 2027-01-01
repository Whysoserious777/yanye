<script setup lang="ts">
import { describeRequest, type KnowledgeRequest } from "./knowledgeRequests"
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import {
  Plus,
  History,
  PanelRightClose,
  SendHorizontal,
  Square,
  Trash2,
  PenLine,
  BookOpen,
} from "lucide-vue-next"
import { ElMessage, ElMessageBox } from "element-plus"
import { api, errorCode, errorText } from "../app/data"
import { readSettings, withModel } from "../app/models"

import {
  planLabels,
  modeName,
  type Mode,
  type Plan,
  type Proposal,
} from "./researchPlan"
type Chapter = { title: string; focus: string }
type Answer = {
  plan?: Plan
  reply: string
  direction?: string
  requirements?: string
  title?: string
  outline?: { chapters: Chapter[] }
}
type Sources = {
  sources: { title: string; abstract: boolean }[]
  passages: {
    version_id: string
    paper: number
    title?: string
    year?: number | null
    pages?: number[]
    section?: string
    authors?: string
    doi?: string
    page: number | null
    paragraph: number
    text: string
  }[]
}
type Turn = Sources & {
  kind?: Mode
  queries?: string[]
  requests?: KnowledgeRequest[]
  rounds?: number
  stop_reason?: string
  additional?: number
  lexical_count?: number
  input_tokens?: number
  version: number
  message: string
  route: string
  answer: Answer
}
type Thread = { id: string; revision: number; title: string; turns: Turn[] }
type Preview = Sources & {
  papers: number
  route: string
  profile_id: string
  revision: number
  preview_id: string
  input_tokens: number
  output_tokens: number
  materials: number
  comparisons: number
  history: number
  evidence_keys: string[]
}
const props = defineProps<{
  user: string
  id?: string
  version?: number
  dirty: boolean
  kind: Mode | ""
  paperTitles: string[]
  confirmed: boolean
  papers: number
  chapters: Chapter[]
  visible: boolean
}>()
const emit = defineEmits<{
  locate: [version: string, page: number | null]
  close: []
  adopt: [field: string, value: string | Chapter[] | Proposal]
}>()
const modes: Record<string, string> = {
  auto: "自动识别",
  casual: "闲聊",
  direction: "研究方向",
  outline: "大纲设计",
  body: "正文讨论",
}
const labels: Record<string, string> = { ...modes, clarify: "识别意图" }
const url = "/manuscripts/" + props.id + "/discussions"
const list = ref<Thread[]>([]),
  current = ref<Thread>(),
  history = ref(false),
  busy = ref(false)
const message = ref(""),
  mode = ref("auto"),
  chapter = ref<number>(),
  partial = ref(""),
  pending = ref("")
const log = ref<HTMLDivElement>(),
  input = ref<HTMLTextAreaElement>()
const preview = ref<Preview>(),
  profileName = ref(""),
  activeRoute = ref("")
let controller: AbortController | undefined,
  closed = false
const chapterPicker = ref<HTMLSelectElement>()
const bodyHint = "正文讨论需先保存自定义或已选研究方向，并确认大纲"
const blocked = computed(() =>
  !props.id
    ? "请先创建文稿"
    : props.dirty
      ? "请先返回文稿保存修改，再发送消息"
      : mode.value === "body" && !props.confirmed
        ? bodyHint
        : mode.value === "body" && !chapter.value
          ? "请选择讨论章节"
          : "",
)
function reset() {
  preview.value = undefined
  activeRoute.value = ""
}
watch(
  () => [props.version, props.dirty],
  () => {
    reset()
    chapter.value = undefined
  },
)
watch(
  () => props.confirmed,
  (ok) => {
    if (!ok && mode.value === "body") mode.value = "auto"
  },
)
watch([mode, chapter], reset)
watch(
  () => props.visible,
  (v) => {
    if (v) {
      history.value = false
      scroll()
      nextTick(() => input.value?.focus())
    }
  },
)
function scroll() {
  nextTick(() => {
    if (log.value) log.value.scrollTop = log.value.scrollHeight
  })
}
function suggest(k: string, q: string) {
  choose(k)
  message.value = q
}
function choose(value: string) {
  history.value = false
  mode.value = value
  nextTick(() => input.value?.focus())
}
defineExpose({ choose, suggest })
onBeforeUnmount(() => {
  closed = true
  controller?.abort()
})
async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  try {
    await action()
  } catch (e) {
    if (controller) reset()
    if (mode.value === "auto" && props.confirmed && !chapter.value && errorCode(e) === "SELECT_CHAPTER") {
      mode.value = "body"
      void nextTick(() => chapterPicker.value?.focus())
      ElMessage.info("已识别为正文讨论，请选择章节后继续发送")
      return
    }
    if (!closed && e !== "cancel" && e !== "close")
      ElMessage.error(
        controller?.signal.aborted
          ? "已停止，已发出的请求可能计费"
          : errorText(e),
      )
  } finally {
    busy.value = false
    controller = undefined
    partial.value = ""
    pending.value = ""
  }
}
async function refresh() {
  list.value = (await api.get(url)).data
}
onMounted(() => {
  if (props.id)
    run(async () => {
      await refresh()
      if (list.value.length) {
        current.value = (await api.get(url + "/" + list.value[0].id)).data
        scroll()
      }
    })
})
function select(row?: Thread) {
  run(async () => {
    current.value = row ? (await api.get(url + "/" + row.id)).data : undefined
    history.value = false
    message.value = ""
    chapter.value = undefined
    reset()
    choose("auto")
    scroll()
  })
}
function removeThread(row: Thread) {
  run(async () => {
    await ElMessageBox.confirm(
      "永久删除「" +
        row.title +
        "」的全部问答？此操作无法撤销，已采用的文稿内容和参考论文会保留。",
      "删除对话",
      {
        type: "warning",
        confirmButtonText: "永久删除",
        cancelButtonText: "取消",
      },
    )
    if (closed) return
    await api.delete(url + "/" + row.id, { params: { revision: row.revision } })
    list.value = list.value.filter((item) => item.id !== row.id)
    if (current.value?.id === row.id) {
      current.value = undefined
      message.value = ""
      chapter.value = undefined
      reset()
      choose("auto")
    }
    ElMessage.success("已删除对话")
  })
}
function rename(row: Thread) {
  run(async () => {
    const { value } = await ElMessageBox.prompt("对话名称", "重命名", {
      inputValue: row.title,
      inputPattern: /^.{1,100}$/,
    })
    const updated = (
      await api.patch(url + "/" + row.id, {
        title: value,
        revision: row.revision,
      })
    ).data
    if (row.id === current.value?.id) current.value = updated
    reset()
    await refresh()
  })
}
function send() {
  if (blocked.value || !message.value.trim() || busy.value) return
  run(async () => {
    const version = props.version
    const data = {
      message: message.value,
      mode: mode.value,
      thread: current.value?.id,
      chapter: chapter.value,
    }
    const valid = () =>
      !closed &&
      !props.dirty &&
      version === props.version &&
      data.message === message.value &&
      data.mode === mode.value &&
      data.chapter === chapter.value
    const request = new AbortController()
    controller = request
    pending.value = message.value
    reset()
    scroll()
    const dispatch = async (route: string) => {
      const p = (
        await api.post<Preview>(
          url + "/preview",
          { ...data, mode: route },
          {
            headers: { "If-Match": String(version) },
            timeout: 80000,
            signal: request.signal,
          },
        )
      ).data
      if (!valid() || !controller || controller.signal.aborted) return
      activeRoute.value = p.route
      scroll()
      const profile = (await readSettings(props.user)).items.find(
        (x) => x.id === p.profile_id && x.revision === p.revision,
      )
      if (!profile) {
        reset()
        throw new Error("模型已变更，请重新发送")
      }
      if (!valid() || controller.signal.aborted) return
      profileName.value = profile.model
      // 意图识别只做一次，识别成功后按新模式重新获取资料。
      if (p.route === "clarify" && route !== "auto") {
        throw new Error("请手动选择讨论模式")
      }
      if (p.route === "body") {
        if (!props.confirmed) throw new Error(bodyHint)
        if (!data.chapter) throw new Error("请先选择讨论章节")
      }
      scroll()
      const result = await withModel<Thread | { suggested: string }>(
        props.user,
        profile,
        url,
        {
          ...data,
          mode: route,
          preview_id: p.preview_id,
          evidence_keys: p.evidence_keys,
          confirmed: true,
        },
        360000,
        version,
        {
          signal: request.signal,
          partial: (text) => {
            partial.value = text
            scroll()
          },
        },
      )
      if (!valid() || controller.signal.aborted) return
      if ("suggested" in result) {
        if (result.suggested === "unknown")
          ElMessage.info("暂时无法判断，请手动选择讨论模式")
        else if (route === "auto") {
          if (result.suggested === "body" && !props.confirmed)
            throw new Error(bodyHint)
          await dispatch(result.suggested)
        }
        return
      }
      const last = result.turns[result.turns.length - 1]
      preview.value = {
        ...p,
        passages: last.passages,
        input_tokens: last.input_tokens ?? p.input_tokens,
      }
      current.value = result
      message.value = ""
      list.value = [result, ...list.value.filter((x) => x.id !== result.id)]
      scroll()
    }
    await dispatch(data.mode)
  })
}
function adopt(field: string, value: string | Chapter[] | Proposal) {
  if (props.dirty || busy.value) return
  emit("adopt", field, value)
}
function editSuggestion(text: string) {
  run(async () => {
    const { value } = await ElMessageBox.prompt("研究方向", "修改后采用", {
      customClass: "direction-editor",
      confirmButtonText: "采用修改",
      cancelButtonText: "取消",
      inputValue: text,
      inputType: "textarea",
      inputValidator: (v) => !!v.trim() && v.length <= 3000,
    })
    if (!closed && !props.dirty) emit("adopt", "direction", value)
  })
}
</script>
<template>
  <Teleport to="body"
    ><div
      v-show="visible"
      class="assistant"
      role="dialog"
      aria-modal="true"
      aria-label="AI 写作助手"
      @keydown.esc="emit('close')"
    >
      <header>
        <BookOpen /><strong
          >AI 写作助手{{ kind ? " · " + modeName[kind] : "" }}</strong
        >
        <button
          title="新建对话"
          aria-label="新建对话"
          :disabled="busy"
          @click="select()"
        >
          <Plus />新建
        </button>
        <button
          class="toggle"
          title="历史对话"
          aria-label="历史对话"
          :disabled="busy"
          @click="history = !history"
        >
          <History />历史
        </button>
        <button aria-label="收起写作助手" @click="emit('close')">
          <PanelRightClose />返回文稿
        </button>
      </header>
      <div class="workspace">
        <aside :class="{ expanded: history }">
          <h3>历史对话</h3>
          <p v-if="!list.length">还没有对话记录</p>
          <div
            v-for="r in list"
            :key="r.id"
            class="row"
            :class="{ active: r.id === current?.id }"
          >
            <button :disabled="busy" @click="select(r)">
              {{ r.title }}</button><button
              aria-label="重命名"
              :disabled="busy"
              @click="rename(r)"
            >
              <PenLine />
            </button>
            <button
              aria-label="删除对话"
              title="删除对话"
              class="delete-thread"
              :disabled="busy"
              @click="removeThread(r)"
            >
              <Trash2 />
            </button>
          </div>
        </aside>
        <section class="conversation">
          <div class="tools">
            <select v-model="mode" aria-label="对话模式" :disabled="busy">
              <option
                v-for="(name, id) in modes"
                :key="id"
                :value="id"
                :disabled="id === 'body' && !confirmed"
              >
                {{ name }}
              </option>
            </select>
            <small v-if="!confirmed">{{ bodyHint }}</small>
            <select
              v-if="confirmed && ['body', 'auto'].includes(mode)"
              v-model="chapter"
              ref="chapterPicker"
              aria-label="讨论章节"
              :disabled="busy"
            >
              <option :value="undefined">选择章节</option>
              <option v-for="(c, i) in chapters" :key="i" :value="i + 1">
                {{ i + 1 }}. {{ c.title }}
              </option>
            </select>
          </div>
          <details
            class="selected-papers"
            v-if="paperTitles.length"
            :key="paperTitles.join('|')"
          >
            <summary>
              <strong
                >已选 {{ papers }} 篇{{
                  mode === "casual" ? " · 闲聊不使用" : ""
                }}</strong
              ><span
                >{{ paperTitles.slice(0, 2).join("　/　")
                }}{{ papers > 2 ? " 等" : "" }}</span
              >
            </summary>
            <ol>
              <li v-for="(title, i) in paperTitles" :key="i">{{ title }}</li>
            </ol>
          </details>
          <div v-else class="no-papers">未选择参考论文 · 可返回文稿勾选</div>
          <div class="feed" ref="log" @click="history = false">
            <div class="welcome" v-if="!current && !pending">
              <h3>从一个研究问题开始</h3>
              <p>
                {{
                  papers
                    ? "已选 " + papers + " 篇论文，可结合这些文献讨论。"
                    : "可以先聊自己的想法，也可以在文稿中选择参考论文。"
                }}
              </p>
              <button
                v-for="(q, k) in {
                  direction: '这些文献有哪些值得研究的空白？',
                  outline: '根据当前方向设计一份大纲',
                  body: '这一章的论证需要哪些证据？',
                }"
                :key="k"
                :disabled="busy || (k === 'body' && !confirmed)"
                @click="suggest(k, q)"
              >
                {{ q }}
              </button>
            </div>
            <article v-for="(t, i) in current?.turns" :key="i">
              <div class="question">{{ t.message }}</div>
              <small
                >{{ labels[t.route] }}
                {{ t.version !== version ? " · 旧版文稿" : "" }}</small
              >
              <p>{{ t.answer.reply }}</p>
              <details v-if="t.sources.length">
                <summary>
                  参考范围 · {{ t.sources.length }} 篇论文 ·
                  {{
                    t.passages.length
                      ? t.passages.length + " 个原文片段"
                      : "未检索到原文"
                  }}
                  <span v-if="t.stop_reason"> · {{ t.rounds }} 轮检索</span>
                </summary>
                <p v-if="t.stop_reason">{{ t.stop_reason }}</p>
                <p v-if="t.lexical_count">
                  其中 {{ t.lexical_count }} 个片段来自已解析原文的关键词检索
                </p>
                <p v-if="t.queries?.length">
                  补检新增 {{ t.additional }} 个片段 ·
                  {{
                    t.requests?.length
                      ? t.requests.length + " 项补查"
                      : t.queries.join(" / ")
                  }}
                </p>
                <p v-for="r in t.requests" :key="r.query">
                  {{ describeRequest(r) }}
                </p>
                <div v-for="(s, j) in t.sources" :key="j">
                  [{{ j + 1 }}] {{ s.title }} ·
                  {{ s.abstract ? "含摘要" : "题录" }} ·
                  {{
                    t.passages.some((p) => p.paper === j + 1)
                      ? "本轮命中原文"
                      : "本轮无原文命中"
                  }}
                </div>
                <blockquote v-for="(r, j) in t.passages" :key="j">
                  片段 {{ j + 1 }} · [{{ r.paper }}]
                  {{
                    [r.title, r.year, r.authors, r.doi, r.section]
                      .filter(Boolean)
                      .join(" · ")
                  }}
                  {{
                    r.pages?.length
                      ? "第 " + r.pages.join("、") + " 页"
                      : r.page
                        ? "第 " + r.page + " 页"
                        : ""
                  }}
                  命中第 {{ r.paragraph }} 段<br />{{ r.text }}
                  <button
                    v-if="r.version_id"
                    @click="emit('locate', r.version_id, r.page)"
                  >
                    查看原文
                  </button>
                </blockquote>
              </details>
              <fieldset :disabled="busy || dirty || t.version !== version">
                <div v-if="t.answer.direction" class="suggest">
                  <b>建议研究方向</b>
                  <p>{{ t.answer.direction }}</p>
                  <button @click="adopt('direction', t.answer.direction)">
                    采用此方向</button
                  ><button @click="editSuggestion(t.answer.direction)">
                    修改后采用
                  </button>
                </div>
                <div v-if="t.answer.plan && t.kind" class="suggest">
                  <b>{{ modeName[t.kind] }} · 方案建议</b>
                  <template
                    v-for="(label, key) in planLabels[t.kind]"
                    :key="key"
                  >
                    <p v-if="t.answer.plan[key]">
                      <strong>{{ label }}</strong
                      ><br />{{ t.answer.plan[key] }}
                    </p>
                  </template>
                  <button @click="adopt('plan', { plan: t.answer.plan })">
                    填入建议项
                  </button>
                  <button
                    v-if="t.answer.direction"
                    @click="
                      adopt('plan', {
                        plan: t.answer.plan,
                        direction: t.answer.direction,
                      })
                    "
                  >
                    采用方向和方案
                  </button>
                  <small>仅覆盖列出的字段，可修改后保存。</small>
                </div>
                <div v-if="t.answer.title" class="suggest">
                  {{ t.answer.title }}
                  <button @click="adopt('title', t.answer.title)">
                    采用标题
                  </button>
                </div>
                <div v-if="t.answer.requirements" class="suggest">
                  {{ t.answer.requirements }}
                  <button @click="adopt('requirements', t.answer.requirements)">
                    采用写作要求
                  </button>
                </div>
                <div v-if="t.answer.outline" class="suggest">
                  <b>建议大纲</b>
                  <div v-for="(c, j) in t.answer.outline.chapters" :key="j">
                    <del
                      v-if="
                        chapters[j] &&
                        (chapters[j].title !== c.title ||
                          chapters[j].focus !== c.focus)
                      "
                      >{{ chapters[j].title }} · {{ chapters[j].focus }}</del
                    >
                    <p>{{ j + 1 }}. {{ c.title }}<br />{{ c.focus }}</p>
                  </div>
                  <del
                    v-for="c in chapters.slice(
                      t.answer.outline.chapters.length,
                    )"
                    :key="c.title"
                    >{{ c.title }} · {{ c.focus }}</del
                  >
                  <button @click="adopt('outline', t.answer.outline.chapters)">
                    采用大纲
                  </button>
                </div>
              </fieldset>
            </article>
            <div v-if="pending" aria-live="polite">
              <div class="question">{{ pending }}</div>
              <small>{{ labels[activeRoute] }}</small>
              <p>{{ partial || "正在思考…" }}</p>
            </div>
            <details class="suggest" v-if="preview && !busy">
              <summary>本轮使用的资料</summary>
              <b>{{ labels[preview.route] }} · {{ profileName }}</b>
              <p v-if="preview.route === 'clarify'">
                意图不明确。仅发送问题与上次模式进行分类，或手动选择模式跳过分类。
              </p>
              <template v-else
                ><p v-if="preview.route === 'casual'">仅使用闲聊记录和问题</p>
                <p v-else>
                  文稿信息、方向与写作要求，{{ preview.papers }} 篇论文、{{
                    preview.materials
                  }}
                  份材料、{{ preview.comparisons }} 项对比{{
                    ["outline", "body"].includes(preview.route)
                      ? "，含大纲"
                      : ""
                  }}
                </p>
                <details v-if="preview.sources.length">
                  <summary>
                    查看资料 · {{ preview.passages.length }} 个原文片段
                  </summary>
                  <p v-for="(s, i) in preview.sources" :key="i">
                    [{{ i + 1 }}] {{ s.title }} ·
                    {{ s.abstract ? "含摘要" : "仅题录" }}
                  </p>
                  <p v-for="(r, i) in preview.passages" :key="i">
                    [{{ r.paper }}] {{ r.text }}
                  </p>
                </details>
                <small>相关历史 {{ preview.history }} 轮</small></template
              >
              <p>
                主回答预计输入 {{ preview.input_tokens }}，输出上限
                {{ preview.output_tokens }} tokens
              </p>
            </details>
          </div>
          <footer>
            <small v-if="blocked"
              >{{ blocked }}
              <button @click="emit('close')">返回文稿</button></small
            >
            <small v-else-if="mode === 'auto' && confirmed && !chapter"
              >讨论正文前请先选择章节</small
            >
            <textarea
              aria-label="写作问题"
              v-model="message"
              maxlength="4000"
              :disabled="busy"
              ref="input"
              placeholder="说说你的想法…"
              @keydown.ctrl.enter.prevent="send"
            />
            <div class="row">
              <small v-if="!busy">Ctrl + Enter 发送</small>
              <button v-if="busy && controller" @click="controller.abort()">
                <Square />停止
              </button>
              <small v-else-if="busy">正在准备…</small>
              <button
                class="submit"
                v-else
                :disabled="!!blocked || busy || !message.trim()"
                @click="send"
              >
                发送 <SendHorizontal />
              </button>
            </div>
          </footer>
        </section>
      </div></div
  ></Teleport>
</template>
<style>
.el-message-box.direction-editor {
  width: min(820px, 94vw);
  max-width: 94vw;
  max-height: 92dvh;
  overflow: auto;
  padding: 22px;
}
.direction-editor .el-textarea__inner {
  height: clamp(180px, 46dvh, 540px);
  line-height: 1.85;
  font-size: 16px;
  resize: vertical;
  padding: 14px;
}
</style>
<style scoped>
.delete-thread:hover {
  background: #ffedeb;
  color: #a93123;
}
.selected-papers,
.no-papers {
  background: #f6faf9;
  padding: 8px 16px;
  color: #506962;
  font-size: 13px;
  border-bottom: 1px solid #deebe6;
  max-height: 25dvh;
  overflow: auto;
  flex: none;
}
.selected-papers summary {
  display: flex;
  align-items: center;
  gap: 12px;
}
.selected-papers summary:after {
  content: "展开";
  flex: none;
}
.selected-papers[open] summary:after {
  content: "收起";
}
.selected-papers strong {
  flex: none;
}
.selected-papers span {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  flex: 1;
}
.selected-papers ol {
  list-style: decimal;
  padding-left: 23px;
  line-height: 2;
}
.assistant {
  background: white;
  position: sticky;
  top: 28px;
  height: calc(100dvh - 114px);
  align-self: start;
  display: flex;
  flex-direction: column;
  border: 1px solid #cadbd6;
  border-radius: 14px;
  overflow: hidden;
  font-size: 14px;
  line-height: 1.7;
  overflow-wrap: anywhere;
  min-width: 0;
}
header,
.tools,
.row,
button {
  display: flex;
  align-items: center;
  gap: 7px;
}
header {
  background: #124e45;
  color: white;
  padding: 14px 16px;
  font-size: 16px;
}
header strong,
.row > :first-child {
  margin-right: auto;
}
button {
  color: #146451;
  font-weight: 550;
  text-align: left;
  padding: 5px;
  transition: background 0.18s;
  border-radius: 6px;
}
button:hover {
  background: #dcefe9;
}
header button {
  color: white;
}
header button:hover {
  background: #ffffff21;
}
button:disabled,
fieldset:disabled button {
  opacity: 0.5;
}
svg {
  width: 18px;
  height: 18px;
  flex: none;
}
.tools {
  padding: 12px 16px;
  border-bottom: 1px solid #e0eae7;
}
select {
  min-width: 0;
  background: #eef6f3;
  border-radius: 6px;
  padding: 5px;
  color: #155648;
}
.feed {
  overflow: auto;
  flex: 1;
  min-height: 0;
  padding: 16px;
  overscroll-behavior: contain;
}
h3 {
  font-size: 18px;
  font-weight: 600;
}
.welcome {
  margin: 12% 0;
}
.welcome button {
  padding: 11px 0;
  width: 100%;
  border-bottom: 1px solid #e3ece9;
  border-radius: 0;
}
article {
  margin-bottom: 20px;
}
small,
.welcome p,
del {
  color: #526c65;
}
p,
.question {
  white-space: pre-wrap;
  margin: 8px 0 12px;
}
.question {
  background: #e2f2ec;
  padding: 9px 14px;
  border-radius: 12px 12px 2px 12px;
  margin-left: auto;
  width: fit-content;
  max-width: 92%;
}
.suggest,
blockquote {
  background: #f1f7f5;
  border-left: 3px solid #378576;
  padding: 12px;
  margin: 12px 0;
}
.suggest button,
del {
  display: block;
}
summary {
  cursor: pointer;
  color: #176859;
}
footer {
  margin: 10px 14px 15px;
  border: 1px solid #bed4ce;
  border-radius: 10px;
  padding: 10px;
}
footer:focus-within {
  border-color: #176859;
}
textarea {
  width: 100%;
  min-height: 64px;
  resize: vertical;
  max-height: 25dvh;
  padding: 4px;
}
.submit,
.submit:hover {
  background: #156353;
  color: white;
  padding: 6px 12px;
}
:global(body:has(.assistant:not([style*="display: none"]))) {
  overflow: hidden;
}
.workspace {
  display: grid;
  grid-template-rows: minmax(0, 1fr);
  grid-template-columns: clamp(230px, 21vw, 320px) minmax(0, 1fr);
  flex: 1;
  min-height: 0;
  position: relative;
}
.assistant aside {
  position: static;
  height: auto;
  width: auto;
  display: block;
  min-height: 0;
}
.assistant .row {
  min-height: 0;
  border-top: 0;
  padding-block: 4px;
}
aside {
  background: #f4f8f7;
  border-right: 1px solid #dce9e5;
  padding: 18px 14px;
  overflow: auto;
  overscroll-behavior: contain;
}
aside h3 {
  font-size: 15px;
  margin: 4px 8px 14px;
  color: #365b51;
}
aside .row {
  border-radius: 8px;
  padding: 6px 4px;
  margin-bottom: 4px;
}
aside .active {
  background: #d9eee7;
}
aside button:first-child {
  display: block;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  flex: 1;
  min-width: 0;
  color: #26483e;
}
.conversation {
  display: flex;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
}
.tools {
  flex-wrap: wrap;
}
.feed {
  padding: 24px max(18px, calc((100% - 820px) / 2));
  font-size: 16px;
  line-height: 1.85;
}
footer {
  width: min(840px, calc(100% - 28px));
  margin: 12px auto 20px;
  box-shadow: 0 4px 22px #124e4510;
}
fieldset {
  min-width: 0;
  border: none;
  padding: 0;
  margin: 0;
}
.toggle {
  display: none;
}
option:disabled {
  color: #919f9b;
}
button:disabled {
  cursor: not-allowed;
}
@media (max-width: 740px) {
  .workspace {
    display: flex;
  }
  .conversation {
    flex: 1;
  }
  .assistant aside {
    display: none;
  }
  .assistant aside.expanded {
    display: block;
    position: absolute;
    inset: 0 auto 0 0;
    width: min(86vw, 320px);
    z-index: 1;
    box-shadow: 8px 0 28px #183d3821;
  }
  .toggle {
    display: flex;
  }
  header {
    font-size: 14px;
    gap: 3px;
    padding: 10px 6px;
  }
  header > svg {
    display: none;
  }
  .feed {
    font-size: 15px;
  }
}
@media screen {
  .assistant {
    position: fixed;
    inset: 0;
    height: 100dvh;
    border-radius: 0;
    z-index: 1000;
  }
}
</style>
