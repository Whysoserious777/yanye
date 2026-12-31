<script setup lang="ts">
import { nextTick, ref, watch } from "vue";
import { ElDialog } from "element-plus";
import { usePaperChat, type Turn, type Conversation } from "./usePaperChat";
import TranslatedText from "./TranslatedText.vue";
import {
  Archive,
  ArchiveRestore,
  GitBranch,
  Trash2,
  Pencil,
  Plus,
  PanelLeft,
  ArrowUp,
  MessageSquareText,
} from "lucide-vue-next";
import { errorText, useLibrary } from "../app/data";
import { hasKey, readSettings, withModel, type Profile } from "../app/models";
import CitedText from "./CitedText.vue";
import EvidenceList from "./EvidenceList.vue";
import { evidenceFor, type Evidence } from "./reading";

type Selection = { text: string; page_no: number | null };
type Mode = "selection" | "fulltext";
type Answer = Turn & { conversation: Conversation };
const props = defineProps<{
  version: string;
  paperTitle?: string;
  selection: Selection | null;
}>();
const emit = defineEmits<{ jump: [page: number, box: number[] | null] }>();
const user = useLibrary().user!.id;
const path = "/versions/" + props.version + "/ask";
const show = ref(false),
  busy = ref(false),
  error = ref("");
const mode = ref<Mode>("fulltext");
const current = ref<Selection | null>(null);
const model = ref<Profile>();
const {
  active,
  turns,
  thread,
  loading,
  archived,
  drawer,
  editing,
  title,
  question,
  selected,
  visible,
  bottom,
  choose,
  load,
  change,
  branch,
  removeChat,
  received,
} = usePaperChat(props.version, error);
const pending = ref("");
const input = ref<HTMLTextAreaElement>();
const date = new Intl.DateTimeFormat("zh-CN", {
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
async function fork(turn: Turn) {
  if (busy.value || !(await branch(turn.number))) return;
  mode.value = turn.mode === "selection" ? "selection" : "fulltext";
  current.value = turn.selection || props.selection || null;
  await nextTick();
  input.value?.focus();
}
function sendKey(e: KeyboardEvent) {
  if (e.isComposing || e.shiftKey || e.key !== "Enter") return;
  e.preventDefault();
  void ask();
}
const modelLoaded = ref(false);
// 等待回答时允许关窗，重新打开仍保留本轮会话。
let epoch = 0;
const refs = (result: Turn) => result.evidence.map((item) => item.ref);
const hasCitation = (result: Turn) => /\[\d+\]/.test(result.answer);
async function loadModel() {
  const at = epoch;
  try {
    const settings = await readSettings(user);
    if (at !== epoch) return;
    model.value = settings.items.find(
      (item) =>
        item.id === (settings.bindings.reader || settings.main_profile_id),
    );
  } catch (e) {
    if (at === epoch) error.value = errorText(e);
  } finally {
    if (at === epoch) modelLoaded.value = true;
  }
}
function open(initial: Mode = "fulltext") {
  if (busy.value) {
    show.value = true;
    bottom();
    return;
  }
  drawer.value = false;
  epoch += 1;
  mode.value = initial;
  current.value = props.selection ? { ...props.selection } : null;
  void load();
  error.value = "";
  show.value = true;
  model.value = undefined;
  modelLoaded.value = false;
  void loadModel();
}
defineExpose({ open });
watch(mode, () => {
  error.value = "";
});
async function ask() {
  const profile = model.value;
  const scope = mode.value;
  const selection = current.value;
  if (
    !profile ||
    !modelLoaded.value ||
    busy.value ||
    loading.value ||
    selected.value?.archived
  )
    return;
  if (!hasKey(user, profile)) {
    error.value = "请先在模型设置中为阅读模型填写 API Key";
    return;
  }
  if (scope === "selection" && !selection) {
    error.value = "请先在原文中选中一段文字";
    return;
  }
  const text = question.value.trim();
  if (!text) {
    error.value = "请输入问题";
    return;
  }
  busy.value = true;
  error.value = "";
  pending.value = text;
  question.value = "";
  bottom();
  const at = ++epoch;
  try {
    const payload: Record<string, unknown> = {
      profile_id: profile.id,
      revision: profile.revision,
      mode: scope === "fulltext" ? "retrieval" : scope,
      question: text,
      save_history: true,
      conversation_id: active.value || null,
      language: "zh",
    };
    if (scope === "selection" && selection) {
      payload.selection = {
        text: selection.text,
        page_no: selection.page_no,
      };
    }
    const answer = await withModel<Answer>(
      user,
      profile,
      path,
      payload,
      scope === "fulltext" ? 600000 : 200000,
    );
    if (at === epoch)
      received(
        answer,
        text,
        scope === "selection" && selection ? selection : undefined,
      );
  } catch (e) {
    if (at === epoch) {
      error.value = errorText(e);
      question.value = text;
    }
  } finally {
    busy.value = false;
    pending.value = "";
    if (show.value) void nextTick(() => input.value?.focus());
  }
}
function jumpEvent(evidence: Evidence) {
  if (!evidence.page_no) {
    error.value = "该证据缺少页码定位，请直接在原文中查找。";
    return;
  }
  show.value = false;
  emit("jump", evidence.page_no, evidence.bbox);
}
function cite(result: Turn, ref: number) {
  const evidence = evidenceFor(result.evidence, ref);
  if (evidence) jumpEvent(evidence);
}
function jump(page: number, box: number[] | null) {
  show.value = false;
  emit("jump", page, box);
}
</script>
<template>
  <button class="reading-entry" @click="open()">
    <MessageSquareText :size="16" />问答
  </button>
  <ElDialog
    v-model="show"
    @opened="bottom"
    append-to-body
    title="论文问答"
    :show-close="true"
    top="5vh"
    width="min(1040px,96vw)"
    class="qa-panel"
  >
    <template #header>
      <div class="chat-header">
        <button aria-label="切换会话列表" @click="drawer = !drawer">
          <PanelLeft />
        </button>
        <strong>论文问答</strong><span>{{ paperTitle || "当前论文" }}</span>
      </div>
    </template>
    <section class="panel" data-qa-panel :class="{ expanded: drawer }">
      <div class="history">
        <button class="new" :disabled="busy || loading" @click="choose('')">
          <Plus />新建会话
        </button>
        <div class="filters">
          <button :class="{ on: !archived }" @click="archived = false">
            历史会话
          </button>
          <button :class="{ on: archived }" @click="archived = true">
            已归档
          </button>
        </div>
        <div class="history-scroll">
          <button
            v-for="item in visible"
            :key="item.id"
            class="thread-link"
            :class="{ chosen: active === item.id }"
            :disabled="busy || loading"
            @click="choose(item.id)"
            :title="item.title"
          >
            <span>{{ item.title }}</span><time>{{
              date.format(new Date(item.updated_at))
            }}</time>
          </button>
          <p v-if="!visible.length && !loading" class="hint">
            {{ archived ? "暂无归档会话" : "首次提问后自动保存" }}
          </p>
        </div>
      </div>
      <div class="conversation">
        <div class="chat-tools">
          <form
            v-if="editing"
            @submit.prevent="change({ title: title.trim() })"
          >
            <input
              aria-label="会话名称"
              maxlength="80"
              v-model="title"
              @keydown.esc.stop="editing = false"
            />
            <button :disabled="!title.trim() || loading">保存</button>
            <button type="button" @click="editing = false">取消</button>
          </form>
          <template v-else>
            <strong>{{ selected?.title || "新会话" }}</strong>
            <template v-if="selected">
              <button
                aria-label="重命名"
                title="重命名"
                :disabled="busy || loading"
                @click="
                  title = selected.title;
                  editing = true;
                "
              >
                <Pencil />
              </button>
              <button
                :disabled="busy || loading"
                :title="selected.archived ? '恢复会话' : '归档会话'"
                :aria-label="selected.archived ? '恢复会话' : '归档会话'"
                @click="change({ archived: !selected.archived })"
              >
                <ArchiveRestore v-if="selected.archived" /><Archive v-else />
              </button>
              <button
                class="delete-chat"
                title="删除会话"
                aria-label="删除会话"
                :disabled="busy || loading"
                @click="removeChat"
              >
                <Trash2 />
              </button>
            </template>
          </template>
        </div>
        <div class="messages" ref="thread" role="log" aria-label="会话消息">
          <p v-if="loading" class="hint">正在读取会话…</p>
          <div v-else-if="!turns.length && !busy" class="intro">
            <img src="/leaf.svg" alt="" />
            <h3>
              {{
                mode === "selection"
                  ? "想了解这段原文的哪一点？"
                  : "想了解这篇论文的哪一点？"
              }}
            </h3>
            <p>回答中的引用编号可以带你回到原文。</p>
            <button
              v-for="q in mode === 'selection'
                ? ['用通俗的话解释这段内容', '这段话的关键假设是什么？']
                : [
                    '这篇论文解决了什么问题？',
                    '作者如何验证研究结论？',
                    '这项研究有哪些局限？',
                  ]"
              :key="q"
              @click="question = q"
            >
              {{ q }}
            </button>
          </div>
          <article
            v-for="result in turns"
            :key="result.number"
            class="result"
            aria-label="回答结果"
          >
            <div class="mine">
              <blockquote v-if="result.selection">
                <TranslatedText :text="result.selection.text" />
              </blockquote>
              {{ result.question }}
            </div>
            <div class="byline">
              <img src="/leaf.svg" alt="" />研页
              <time>{{ date.format(new Date(result.created_at)) }}</time>
            </div>
            <p v-if="result.retrieval" class="hint" role="status">
              {{
                result.retrieval === "hybrid"
                  ? "已结合语义和关键词检索当前论文"
                  : result.retrieval === "dense"
                    ? "关键词检索暂不可用，本次仅使用语义检索"
                    : "语义检索暂不可用，本次仅使用关键词检索"
              }}
            </p>
            <p v-if="!result.sufficient" class="warn" role="status">
              {{
                result.mode !== "selection"
                  ? "请换用更具体的关键词，或选中相关段落后切换到选段问答。"
                  : "选段未提供足够依据，请补选相关段落后再问，或切换到全文问答。"
              }}
            </p>
            <p class="answer">
              <CitedText
                :text="result.answer"
                :refs="refs(result)"
                @cite="cite(result, $event)"
              />
            </p>
            <p v-if="result.sufficient && !hasCitation(result)" class="hint">
              {{
                result.mode !== "selection"
                  ? "回答未标注原文编号，请核对原文。"
                  : "回答未标注选段编号，请核对原文。"
              }}
            </p>
            <details v-if="result.evidence.length">
              <summary>
                {{ result.mode !== "selection" ? "原文证据" : "依据选段" }} ·
                {{ result.evidence.length }}
              </summary>
              <EvidenceList :evidence="result.evidence" @jump="jump" />
            </details>
            <p v-if="!result.retrieval" class="hint">
              {{
                result.mode !== "selection"
                  ? "回答仅依据本次检索到的原文片段。"
                  : "仅依据选段回答，未使用论文其他部分。"
              }}
            </p>
            <button
              class="branch"
              :disabled="busy || loading"
              :title="'保留前 ' + result.number + ' 轮问答，在新会话中继续'"
              @click="fork(result)"
            >
              <GitBranch />从这里分支
            </button>
          </article>

          <template v-if="busy"
            ><div class="mine">{{ pending }}</div>
            <p class="progress" role="status">正在整理回答…</p></template
          >
        </div>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <div v-if="selected?.archived" class="archived">
          会话已归档
          <button @click="change({ archived: false })">恢复并继续提问</button>
        </div>
        <div v-else class="composer">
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
            {{ mode === "fulltext" ? "仅检索当前论文" : "仅依据选段" }}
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
          <p v-else-if="turns.length" class="hint">
            仅检索当前论文，最多参考最近三轮同范围对话。
          </p>
          <label class="question">
            <textarea
              v-model="question"
              ref="input"
              rows="2"
              aria-label="问题"
              @keydown="sendKey"
              maxlength="1000"
              :placeholder="
                turns.length
                  ? '继续提问…'
                  : mode === 'fulltext'
                    ? '输入关于这篇论文的问题…'
                    : '例如：这段方法使用了哪些数据集？'
              "
              :disabled="busy || (mode === 'selection' && !current)"
            ></textarea>
          </label>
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
              aria-label="发送"
              :disabled="
                busy ||
                loading ||
                !question.trim() ||
                !model ||
                !hasKey(user, model) ||
                (mode === 'selection' && !current)
              "
              @click="ask"
            >
              <ArrowUp v-if="!busy" />{{ busy ? "回答中…" : "发送" }}
            </button>
          </div>
          <p v-if="mode === 'fulltext' && !turns.length" class="hint">
            若尚未解析，请先点击阅读器顶部的「解析」。
          </p>
          <p v-if="mode === 'selection'" class="hint">
            只依据当前选段，可参考同一选段最近三轮对话。
          </p>
        </div>
      </div>
    </section>
    <template #footer>
      <div class="footer">
        <span>会话保存在当前账号 · Enter 发送，Shift + Enter 换行</span>
      </div>
    </template>
  </ElDialog>
</template>
<style scoped>
.branch {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  justify-self: start;
  font-size: 12px;
  padding: 5px 0;
  color: #536c65;
}
.branch:hover {
  color: var(--pine);
  text-decoration: underline;
}
.chat-tools button.delete-chat:hover {
  color: #b42318;
  background: #fff1ef;
}

.panel {
  display: grid;
  grid-template-columns: 228px minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  height: 100%;
  position: relative;
  min-width: 0;
  overflow: hidden;
  border: 1px solid #dce6e2;
  border-radius: 12px;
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
  max-height: 52px;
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
  min-height: 48px;
  padding: 10px;
  border: 1px solid #d5dfdc;
  border-radius: 8px;
  resize: none;
  line-height: 1.6;
}
.actions {
  display: flex;
  justify-content: flex-end;
}
.result {
  display: grid;
  gap: 8px;
  padding: 10px 0 22px;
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
  justify-content: center;
  color: var(--muted);
  font-size: 12px;
  gap: 10px;
}
.footer button {
  min-height: 36px;
  padding: 0 12px;
}

.composer {
  max-height: 60%;
  overflow: auto;
}
.chat-header,
.chat-tools,
.byline,
.chat-tools form,
.filters,
.new {
  display: flex;
  align-items: center;
  gap: 10px;
}
.chat-header {
  height: 30px;
  padding-right: 30px;
}
.chat-header strong {
  font-size: 17px;
  color: #203b37;
  flex: none;
}
.chat-header span,
.chat-tools strong,
.thread-link span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.chat-header span {
  font-size: 13px;
  color: var(--muted);
}
.chat-header button {
  display: none;
}
.panel button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.panel svg,
.chat-header svg {
  width: 17px;
  height: 17px;
}
.history,
.conversation {
  display: flex;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
}
.history {
  background: #f3f7f5;
  border-right: 1px solid #dce6e2;
  padding: 16px 12px;
  gap: 13px;
}
.new {
  justify-content: center;
  border: 1px solid #bbd7cf;
  color: #126958;
  background: white;
  height: 38px;
  flex: none;
  border-radius: 9px;
  font-weight: 600;
}
.filters {
  padding: 0 6px;
  gap: 18px;
  font-size: 13px;
  color: #647871;
}
.filters button {
  padding: 5px 0;
  border-bottom: 2px solid transparent;
}
.filters .on {
  color: #126958;
  font-weight: 600;
  border-color: #126958;
}
.history-scroll,
.messages {
  overflow: auto;
  overscroll-behavior: contain;
  min-height: 0;
}
.history-scroll .hint {
  text-align: center;
  margin-top: 20px;
}
.thread-link {
  width: 100%;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  text-align: left;
  gap: 6px;
  padding: 11px;
  border-radius: 8px;
  color: #263c39;
  margin-bottom: 4px;
}
.thread-link:hover,
.new:hover,
.intro button:hover,
.chat-tools button:hover {
  background: #ebf3f0;
  color: #126958;
}
.thread-link.chosen {
  background: #dceee7;
  color: #095948;
}
time {
  font-size: 11px;
  color: #687d78;
  font-weight: 400;
}
.chat-tools {
  padding: 10px 20px;
  border-bottom: 1px solid #e7eeeb;
  min-height: 51px;
  color: #263c39;
}
.chat-tools strong {
  flex: 1;
}
.chat-tools form {
  width: 100%;
}
.chat-tools input {
  flex: 1;
  min-width: 0;
  padding: 5px 10px;
  border: 1px solid #86b7ab;
  border-radius: 6px;
}
.chat-tools button,
.chat-header button {
  padding: 6px;
  color: #536c65;
  border-radius: 6px;
}
.messages {
  flex: 1;
  padding: 14px clamp(14px, 4vw, 42px);
  scrollbar-gutter: stable;
  color: #263c39;
}
.intro {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
  min-height: 100%;
  gap: 9px;
  padding: 10px 0;
}
.intro img {
  width: 36px;
}
.intro h3 {
  font-size: 21px;
  font-weight: 600;
  line-height: 1.5;
}
.intro p {
  color: var(--muted);
  font-size: 13px;
  margin-bottom: 10px;
}
.intro button {
  border: 1px solid #dce6e2;
  border-radius: 18px;
  padding: 7px 14px;
  text-align: left;
  font-size: 13px;
}
.mine {
  margin: 3px 0 10px auto;
  max-width: 86%;
  width: fit-content;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  background: #e4f3ed;
  color: #17483e;
  line-height: 1.65;
  padding: 10px 15px;
  border-radius: 15px 15px 3px 15px;
}
.mine blockquote {
  font-size: 12px;
  line-height: 1.5;
  border-left: 2px solid #87b7ad;
  padding-left: 8px;
  max-height: 50px;
  overflow: auto;
  color: #506b66;
  margin-bottom: 6px;
}
.byline {
  font-weight: 600;
  color: #126958;
  gap: 6px;
}
.byline img {
  width: 20px;
}
.byline time {
  margin-left: 6px;
}
.result {
  grid-template-columns: minmax(0, 1fr);
}
.result summary {
  cursor: pointer;
  color: #126958;
  font-size: 13px;
}
.answer {
  font-size: 15px;
  white-space: pre-wrap;
}
.progress,
.archived {
  padding: 15px;
  color: #126958;
}
.archived {
  text-align: center;
  background: #f3f7f5;
}
.archived button {
  font-weight: 600;
  text-decoration: underline;
}
.composer {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 5px 10px;
  align-items: center;
  margin: 5px 20px 14px;
  padding: 10px 12px;
  border: 1px solid #cfded8;
  border-radius: 13px;
  box-shadow: 0 3px 10px #16463508;
}
.composer:focus-within {
  border-color: #72aa99;
}
.composer .hint,
.composer .page,
.composer .quote,
.composer .question {
  grid-column: 1/-1;
}
.composer .hint {
  line-height: 1.4;
}
.composer .badge {
  display: none;
}
.question textarea {
  border: 0;
  outline: 0;
  padding: 6px 2px;
  color: #263c39;
  font-size: 14px;
}
.composer .actions {
  grid-column: 2;
  grid-row: 1;
}
.composer .actions button {
  height: 34px;
  white-space: nowrap;
  border-radius: 18px;
  padding: 0 14px;
}
.composer .actions + .hint,
.composer .actions + .hint + .hint {
  grid-column: 1/-1;
}
.conversation > .error {
  margin: 4px 20px;
  font-size: 13px;
}
@media (max-width: 760px) {
  .chat-header button {
    display: flex;
  }
  .panel {
    grid-template-columns: 1fr;
    height: 100%;
  }
  .history {
    display: none;
    position: absolute;
    inset: 0 auto 0 0;
    width: min(250px, 86%);
    z-index: 2;
    box-shadow: 8px 0 20px #16393020;
  }
  .panel.expanded .history {
    display: flex;
  }
  .composer {
    margin: 4px 8px 8px;
    gap: 3px;
    padding: 7px;
  }
  .composer .badge,
  .composer .actions + .hint,
  .composer .actions + .hint + .hint,
  .footer {
    display: none;
  }
  .composer .actions {
    grid-row: 1;
  }
  .composer .actions button {
    padding: 0 10px;
    font-size: 12px;
  }
  .modes button {
    padding: 5px 6px;
    font-size: 12px;
  }
  .intro h3 {
    font-size: 17px;
  }
}
</style>

<style>
.el-dialog.qa-panel {
  display: flex;
  flex-direction: column;
  height: min(90dvh, 900px);
  max-height: 90dvh;
  padding: 0;
  overflow: hidden;
  margin: 5dvh auto;
}
.qa-panel .el-dialog__header {
  padding: 12px 20px;
  margin: 0;
}
.qa-panel .el-dialog__body {
  padding: 0 12px;
  min-height: 0;
  flex: 1;
}
.qa-panel .el-dialog__footer {
  padding: 8px 16px;
}
@media (max-width: 760px) {
  .el-dialog.qa-panel {
    width: 100vw !important;
    height: 100dvh;
    max-height: 100dvh;
    margin: 0;
    border-radius: 0;
  }
  .qa-panel .el-dialog__header {
    padding: 10px;
  }
  .qa-panel .el-dialog__body {
    padding: 0 4px;
  }
  .qa-panel .el-dialog__footer {
    padding: env(safe-area-inset-bottom);
  }
}
</style>
