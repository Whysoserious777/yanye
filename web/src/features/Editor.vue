<script setup lang="ts">
import { inspectPdf } from "../app/pdfMetadata"
import { ref, reactive, computed, onBeforeUnmount } from "vue"
import { ElDialog, ElMessage } from "element-plus"
import { UploadCloud } from "lucide-vue-next"
import {
  api,
  errorText,
  mb,
  list,
  useLibrary,
  type Version,
  type Paper,
  type Project,
} from "../app/data"
const props = defineProps<{ mode: string; paper?: Paper; project: string }>()
const emit = defineEmits<{
  close: []
  select: [id: string]
}>()
const db = useLibrary()
const projectId = ref(props.project)
const fileLimit = computed(() => db.user?.max_file_bytes || 30_000_000)
const busy = ref(false),
  message = ref(""),
  file = ref<File>()
const details = reactive({
  title: props.paper?.title || "",
  authors: props.paper?.authors || "",
  year: props.paper?.year,
  doi: props.paper?.doi || "",
  venue: props.paper?.venue || "",
  abstract: props.paper?.abstract || "",
  goal: "",
})
const titles: Record<string, string> = {
  project: "新建课题",
  upload: "上传论文",
  record: "收藏题录",
  version: "补传 PDF",
  edit: "编辑题录",
  link: "关联课题",
  storage: "个人文件空间",
  add: "从论文库关联",
}
const showMeta = computed(() =>
  ["record", "upload", "edit", "version"].includes(props.mode),
)
titles.profile = "个人中心"
const profile = reactive({
  nickname: db.user?.nickname || db.user?.username || "",
  old_password: "",
  new_password: "",
  confirm_password: "",
})
const candidates = computed(() =>
  db.projects.filter((x) => !props.paper?.project_ids.includes(x.id)),
)
const choices = computed(() =>
  db.papers.filter((x) => !x.project_ids.includes(props.project)),
)
const selected = ref("")
type Original = Version & {
  file_id: string
  title: string
  is_current: boolean
}
const originals = ref<Original[]>([])
if (props.mode === "storage") {
  if (db.demo)
    originals.value = db.versions.map((v) => {
      const item = db.papers.find((p) => p.id === v.paper_id)!
      return {
        ...v,
        file_id: v.id,
        title: item.title,
        is_current: item.current_version_id === v.id,
      }
    })
  else
    list<Original>("/me/storage")
      .then((items) => {
        originals.value = Array.from(
          new Map(items.map((item) => [item.file_id, item])).values(),
        )
      })
      .catch((error) => (message.value = errorText(error)))
}
// 标题相似只提示核对，不能据此合并不同研究。
function normalize(title: string) {
  return title
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]/gu, "")
}
const similar = computed(() => {
  const title = normalize(details.title)
  if (!showMeta.value || !title) return
  const pairs = (s: string) =>
    new Set(Array.from(s.slice(1), (_, i) => s.slice(i, i + 2)))
  const a = pairs(title)
  return db.papers.find((p) => {
    if (p.id === props.paper?.id) return false
    const other = normalize(p.title)
    if (title === other) return true
    if (Math.min(title.length, other.length) < 5) return false
    const b = pairs(other)
    return (
      ([...a].filter((pair) => b.has(pair)).length * 2) / (a.size + b.size) >=
      0.8
    )
  })
})
const scanning = ref(false)
const hint = ref("")
let controller: AbortController | undefined
const filled = new Map<string, unknown>()
onBeforeUnmount(() => controller?.abort())
async function detect(source: Blob | string) {
  controller?.abort()
  const current = (controller = new AbortController())
  scanning.value = true
  hint.value = ""
  const timeout = window.setTimeout(() => current.abort(), 10000)
  try {
    const blob =
      typeof source === "string"
        ? (
            await api.get<Blob>("/versions/" + source + "/file", {
              responseType: "blob",
              signal: current.signal,
            })
          ).data
        : source
    const fields = await inspectPdf(blob, current.signal)
    if (current.signal.aborted) return
    let count = 0
    for (const [key, value] of Object.entries(fields)) {
      if (
        !value ||
        (Reflect.get(details, key) &&
          Reflect.get(details, key) !== filled.get(key))
      )
        continue
      Reflect.set(details, key, value)
      filled.set(key, value)
      count++
    }
    hint.value = count
      ? "已自动填写 " + count + " 项，请核对后保存。"
      : "未识别到可补充的信息，可手动填写。"
  } catch {
    if (controller === current) hint.value = "无法读取题录，可手动填写。"
  } finally {
    window.clearTimeout(timeout)
    if (controller === current) scanning.value = false
  }
}
function choose(f?: File) {
  if (!f || busy.value) return
  controller?.abort()
  controller = undefined
  scanning.value = false
  hint.value = ""
  for (const [key, value] of filled) {
    if (Reflect.get(details, key) === value)
      Reflect.set(details, key, key === "year" ? undefined : "")
  }
  filled.clear()
  if (
    !f.name.toLowerCase().endsWith(".pdf") ||
    !f.size ||
    f.size > fileLimit.value
  ) {
    message.value = "请选择不超过 " + mb(fileLimit.value) + " 的有效 PDF"
    file.value = undefined
    return
  }
  if (!details.title) {
    details.title = f.name.slice(0, -4).slice(0, 500)
    filled.set("title", details.title)
  }
  void detect(f)
  file.value = f
  message.value = ""
}
async function save() {
  if (busy.value || scanning.value) return
  if (showMeta.value && !details.title.trim()) {
    message.value = "请填写标题"
    return
  }
  if (["version", "upload"].includes(props.mode) && !file.value) {
    message.value = "请先选择 PDF 文件"
    return
  }
  busy.value = true
  let saved = false
  try {
    if (props.mode === "profile" && db.user) {
      const { nickname, old_password, new_password, confirm_password } = profile
      if (!nickname) throw new Error("请填写昵称")
      if (old_password || new_password || confirm_password) {
        if (new_password !== confirm_password) throw new Error("两次密码不一致")
        if (
          [old_password, new_password].some((value) => {
            const length = [...value].length
            return length < 8 || length > 16
          })
        )
          throw new Error("原密码和新密码均须为 8 至 16 个字符")
        await api.post("/me/password", {
          old_password,
          new_password,
          confirm_password,
        })
        profile.old_password =
          profile.new_password =
          profile.confirm_password =
            ""
        ElMessage.success("密码已更新，其他会话已失效")
      }
      if (nickname !== db.user.nickname) {
        if (!db.demo) await api.patch("/me", { nickname })
        db.user.nickname = nickname
      }
    } else if (props.mode === "project") {
      const data = { title: details.title, goal: details.goal }
      const project: Project = db.demo
        ? { ...data, id: crypto.randomUUID() }
        : (await api.post("/projects", data)).data
      if (db.demo) db.projects.push(project)
      await db.reload()
      emit("select", project.id)
    } else if (props.mode === "link" || props.mode === "add") {
      const item =
        props.paper || choices.value.find((x) => x.id === selected.value)
      if (!item || !projectId.value) throw new Error("请先选择论文和课题")
      await db.link(item, projectId.value)
      await db.reload()
    } else {
      const { title, authors, year, doi, venue, abstract } = details
      const item = await db.save(
        { title, authors, year: year || undefined, doi, venue, abstract },
        file.value,
        props.paper,
      )
      saved = true
      if (!props.paper && projectId.value) await db.link(item, projectId.value)
      await db.reload()
    }
    ElMessage.success(
      db.demo ? "仅保留在本页，刷新后失效。请登录后保存到个人库。" : "已保存",
    )
    emit("close")
  } catch (error) {
    if (saved) {
      await db.reload()
      ElMessage.warning("论文已入库，但关联课题失败。" + errorText(error))
      emit("close")
    } else message.value = errorText(error)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <ElDialog
    :model-value="true"
    :title="titles[mode]"
    :class="{ 'storage-dialog': mode === 'storage' }"
    :align-center="mode === 'storage'"
    :width="mode === 'storage' ? 'min(760px, 94vw)' : 'min(480px, 94vw)'"
    :close-on-click-modal="false"
    :show-close="!busy"
    :close-on-press-escape="!busy"
    @close="emit('close')"
  >
    <form class="fields" @submit.prevent="save">
      <strong v-if="paper && !showMeta">{{ paper.title }}</strong>
      <template v-if="mode === 'storage' && db.user">
        <b>{{ mb(db.user.used_bytes) }} / {{ mb(db.user.limit_bytes) }}</b>
        <p>相同原件只统计一次。空间不足时请联系维护者。</p>
        <div v-if="originals.length" class="storage-files" aria-label="文件列表" role="list">
          <div v-for="p in originals" :key="p.file_id" class="storage-file" role="listitem">
            <span :title="p.title">{{ p.title }}</span>
            <span>{{ mb(p.size_bytes) }}</span>
          </div>
        </div>
      </template>
      <template v-else>
        <template v-if="mode === 'profile'">
          <p>用户名　{{ db.user?.username }}</p>
          <label
            >昵称<input required v-model.trim="profile.nickname" maxlength="64"
          /></label>
          <template v-if="!db.demo">
            <p>如需修改密码，请填写以下三项。保存后其他设备需重新登录。</p>
            <label
              >原密码<input
                autocomplete="current-password"
                type="password"
                v-model="profile.old_password"
            /></label>
            <label
              >新密码<input
                autocomplete="new-password"
                type="password"
                v-model="profile.new_password"
                placeholder="8 至 16 个字符"
            /></label>
            <label
              >确认密码<input
                autocomplete="new-password"
                type="password"
                v-model="profile.confirm_password"
            /></label>
          </template>
        </template>
        <label
          v-if="mode === 'upload' || mode === 'version'"
          class="drop"
          @dragover.prevent
          @drop.prevent="choose($event.dataTransfer?.files[0])"
        >
          <UploadCloud />{{ file?.name || "点击或拖入 PDF 文件"
          }}<small
            >单文件上限 {{ mb(fileLimit)
            }}{{ db.demo ? "，演示模式不会上传，刷新后失效" : "" }}</small
          >
          <input
            type="file"
            accept=".pdf"
            class="sr-only"
            @change="choose(($event.target as HTMLInputElement).files?.[0])"
          />
        </label>
        <button
          v-if="mode === 'edit' && paper?.current_version_id && !db.demo"
          class="outline-btn"
          type="button"
          :disabled="busy || scanning"
          @click="detect(paper.current_version_id)"
        >
          从 PDF 补全空缺信息
        </button>
        <small v-if="scanning || hint" role="status">{{
          scanning ? "正在本地识别论文信息…" : hint
        }}</small>
        <label v-if="mode === 'project' || showMeta"
          >{{ mode === "project" ? "课题名称" : "论文标题"
          }}<input
            required
            :readonly="mode === 'version'"
            v-model.trim="details.title"
        /></label>
        <label v-if="mode === 'project'"
          >研究目标（可选）<textarea v-model="details.goal"></textarea>
        </label>
        <template v-if="showMeta">
          <label
            v-if="similar && mode !== 'version'"
            :key="details.title"
            class="similar"
            ><span
              ><input required type="checkbox" /> 已核对相似题录《{{
                similar.title
              }}》，确认继续保存。已有全文的论文不支持替换。</span
            ></label
          >
          <label
            >作者<input
              :readonly="mode === 'version' && !!paper?.authors"
              v-model.trim="details.authors"
          /></label>
          <div class="flex gap-3">
            <label class="w-28"
              >年份<input
                v-model.number="details.year"
                :readonly="mode === 'version' && !!paper?.year"
                type="number"
                min="1000"
                max="9999" /></label
            ><label class="flex-1"
              >DOI<input
                :readonly="mode === 'version' && !!paper?.doi"
                v-model.trim="details.doi"
                placeholder="10.…"
            /></label>
          </div>
          <label
            >期刊或会议<input
              v-model.trim="details.venue"
              maxlength="500"
              :readonly="mode === 'version' && !!paper?.venue"
          /></label>
          <label
            >摘要<textarea
              v-model.trim="details.abstract"
              maxlength="20000"
              :readonly="mode === 'version' && !!paper?.abstract"
            ></textarea>
          </label>
        </template>
        <label v-if="mode === 'add'"
          >论文<select required v-model="selected">
            <option value="">
              {{ choices.length ? "请选择论文" : "没有可关联的论文" }}
            </option>
            <option v-for="p in choices" :key="p.id" :value="p.id">
              {{ p.title }}
            </option>
          </select></label
        >
        <label v-if="mode === 'link' || (!paper && showMeta)"
          >关联课题<select v-model="projectId" :required="mode === 'link'">
            <option value="">
              {{
                mode === "link"
                  ? candidates.length
                    ? "请选择课题"
                    : "没有可关联的课题，请先新建"
                  : "仅保存到我的论文"
              }}
            </option>
            <option v-for="p in candidates" :value="p.id" :key="p.id">
              {{ p.title }}
            </option>
          </select></label
        >
      </template>
      <p v-if="message" role="alert" class="error">{{ message }}</p>
      <div class="flex justify-end gap-3">
        <button
          type="button"
          :disabled="busy"
          class="outline-btn"
          @click="emit('close')"
        >
          {{ mode === "storage" ? "关闭" : "取消" }}
        </button>
        <button
          v-if="mode !== 'storage'"
          class="primary"
          :disabled="busy || scanning"
        >
          {{ busy ? "保存中…" : db.demo && file ? "临时预览" : "确认保存" }}
        </button>
      </div>
    </form>
  </ElDialog>
</template>

<style>
.el-dialog.storage-dialog {
  display: flex;
  flex-direction: column;
  max-height: 94dvh;
  margin: auto;
  padding: clamp(14px, 3vw, 24px);
}
.storage-dialog .el-dialog__body {
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.storage-dialog .fields {
  display: flex;
  flex-direction: column;
  gap: clamp(8px, 2vh, 16px);
  min-height: 0;
}
.storage-files {
  overflow-y: auto;
  overscroll-behavior: contain;
}
.storage-file {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 14px;
  padding: 10px 0;
  border-top: 1px solid var(--line);
  line-height: 1.45;
}
.storage-file > :first-child {
  overflow-wrap: anywhere;
}
.storage-file > :last-child {
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
  color: var(--pine);
}
@media (max-height: 480px) {
  .el-dialog.storage-dialog {
    padding-block: 12px;
  }
  .storage-file {
    padding-block: 5px;
  }
}
</style>
