<script setup lang="ts">
import { ref, reactive, computed } from "vue"
import { ElDialog, ElMessage } from "element-plus"
import { UploadCloud, BookOpen } from "lucide-vue-next"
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
  read: [paper: Paper, version: string]
  select: [id: string]
}>()
const db = useLibrary()
const projectId = ref(props.project)
const fileLimit = computed(() => db.user?.max_file_bytes || 30_000_000)
const busy = ref(false),
  message = ref(""),
  file = ref<File>(),
  versions = ref<Version[]>([])
const details = reactive({
  title: props.paper?.title || "",
  authors: props.paper?.authors || "",
  year: props.paper?.year,
  doi: props.paper?.doi || "",
  goal: "",
})
const titles: Record<string, string> = {
  project: "新建课题",
  upload: "上传论文",
  record: "收藏题录",
  version: "补传 PDF",
  edit: "编辑题录",
  link: "关联课题",
  history: "论文版本",
  storage: "个人文件空间",
  add: "从论文库关联",
}
const showMeta = computed(() =>
  ["record", "upload", "edit"].includes(props.mode),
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
if (props.mode === "history" && props.paper) {
  const id = props.paper.id
  if (db.demo) versions.value = db.versions.filter((x) => x.paper_id === id)
  else
    list<Version>("/papers/" + id + "/versions")
      .then((items) => (versions.value = items))
      .catch((error) => (message.value = errorText(error)))
}
function choose(f?: File) {
  if (!f) return
  if (
    !f.name.toLowerCase().endsWith(".pdf") ||
    !f.size ||
    f.size > fileLimit.value
  ) {
    message.value = "请选择不超过 " + mb(fileLimit.value) + " 的有效 PDF"
    file.value = undefined
    return
  }
  if (!details.title || details.title === file.value?.name.slice(0, -4))
    details.title = f.name.slice(0, -4)
  file.value = f
  message.value = ""
}
async function save() {
  if (busy.value) return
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
          !old_password ||
          [...new_password].length < 15 ||
          [...new_password].length > 64
        )
          throw new Error("请输入原密码及 15 至 64 个字符的新密码")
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
      const { title, authors, year, doi } = details
      const item = await db.save(
        { title, authors, year: year || undefined, doi },
        file.value,
        props.paper,
      )
      saved = true
      if (!props.paper && projectId.value) await db.link(item, projectId.value)
      await db.reload()
    }
    ElMessage.success("已保存")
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
    width="min(480px,94vw)"
    :close-on-click-modal="false"
    :show-close="!busy"
    :close-on-press-escape="!busy"
    @close="emit('close')"
  >
    <form class="fields" @submit.prevent="save">
      <strong v-if="paper && !showMeta">{{ paper.title }}</strong>
      <template v-if="mode === 'storage' && db.user">
        <b>{{ mb(db.user.used_bytes) }} / {{ mb(db.user.limit_bytes) }}</b>
        <p>相同原件只统计一次，新旧版本都占用空间。空间不足时请联系维护者。</p>
        <div v-for="p in originals" :key="p.file_id" class="flex gap-3">
          <span class="truncate flex-1" :title="p.title">{{ p.title }}</span
          ><span
            >{{ p.is_current ? "当前" : "历史" }} V{{ p.version_no }} ·
            {{ mb(p.size_bytes) }}</span
          >
        </div>
      </template>
      <template v-else-if="mode === 'history'">
        <button
          v-for="v in versions"
          :key="v.id"
          type="button"
          class="outline-btn"
          @click="emit('read', paper!, v.id)"
        >
          <BookOpen />V{{ v.version_no
          }}<span class="truncate flex-1">{{ v.filename }}</span
          >{{ mb(v.size_bytes) }}
        </button>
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
                placeholder="15 至 64 个字符"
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
            }}{{ db.demo ? "，演示文件刷新后失效" : "" }}</small
          >
          <input
            type="file"
            accept=".pdf"
            class="sr-only"
            @change="choose(($event.target as HTMLInputElement).files?.[0])"
          />
        </label>
        <label v-if="mode === 'project' || showMeta"
          >{{ mode === "project" ? "课题名称" : "论文标题"
          }}<input required v-model.trim="details.title"
        /></label>
        <label v-if="mode === 'project'"
          >研究目标（可选）<textarea v-model="details.goal"></textarea>
        </label>
        <template v-if="showMeta">
          <label v-if="similar" :key="details.title" class="similar"
            ><span
              ><input required type="checkbox" /> 已核对相似题录《{{
                similar.title
              }}》，确认继续保存。若是同一论文的新版本，请改用“补传 PDF”。</span
            ></label
          >
          <label>作者<input v-model.trim="details.authors" /></label>
          <div class="flex gap-3">
            <label class="w-28"
              >年份<input
                v-model.number="details.year"
                type="number"
                min="1000"
                max="9999" /></label
            ><label class="flex-1"
              >DOI<input v-model.trim="details.doi" placeholder="10.…"
            /></label>
          </div>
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
                  : "仅存入个人论文库"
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
          {{ ["history", "storage"].includes(mode) ? "关闭" : "取消" }}
        </button>
        <button
          v-if="!['history', 'storage'].includes(mode)"
          class="primary"
          :disabled="busy"
        >
          {{ busy ? "保存中…" : "确认保存" }}
        </button>
      </div>
    </form>
  </ElDialog>
</template>
