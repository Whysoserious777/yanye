<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import {
  BookOpen,
  ListChecks,
  LibraryBig,
  Clock3,
  Folder,
  FolderPlus,
  Plus,
  FileClock,
  HardDrive,
  LogOut,
  PanelLeft,
  ChevronRight,
  FilePlus2,
  Trash2,
  Upload,
  Search,
  SlidersHorizontal,
  Telescope,
  ExternalLink,
  Download,
  ArrowDownWideNarrow,
  Ellipsis,
  FileText,
  PenLine,
  Link2,
  ChevronLeft,
  ChevronDown,
  Files,
} from "lucide-vue-next"
import { ElDialog, ElMessage } from "element-plus"
import { useLibrary, api, mb, errorText, type Paper } from "../app/data"
import { lockAll, publicLink, host, type Saved } from "../app/models"
import Discover from "./Discover.vue"
import TaskCenter from "./TaskCenter.vue"
import Research from "./Research.vue"
import Writing from "./Writing.vue"
import ModelSettings from "./ModelSettings.vue"
import { initDemo } from "../app/demo"
import Reader from "./Reader.vue"
import KnowledgeSearch from "./KnowledgeSearch.vue"
import Editor from "./Editor.vue"
import Sample from "../shared/Sample.vue"
const route = useRoute(),
  router = useRouter(),
  db = useLibrary()
const active = ref(String(route.params.id || ""))
const query = ref(""),
  sort = ref("new"),
  menu = ref(""),
  mode = ref(""),
  focus = ref<Paper>(),
  reader = ref<{ paper: Paper; version: string; initialPage?: number; initialBox?: number[] | null }>()
const toggle = ref(false),
  page = ref(1),
  shelf = ref(true),
  input = ref<HTMLInputElement>()
const project = computed(() => db.projects.find((x) => x.id === active.value))
const unread = ref(0)
const section = computed(() =>
  route.path.endsWith("/search")
    ? "论文检索"
    : route.path.endsWith("/settings")
      ? "模型设置"
      : route.path === "/tasks"
        ? "任务中心"
        : "",
)
const sourceInfo = ref<Paper>()
const deleting = ref<Paper>()
const removing = ref(false)
const taskRefresh = ref(0)
async function confirmDelete() {
  const paper = deleting.value
  if (!paper || removing.value) return
  removing.value = true
  try {
    const pending = await db.deletePaper(paper)
    deleting.value = undefined
    taskRefresh.value++
    page.value = Math.min(
      page.value,
      Math.max(1, Math.ceil(filtered.value.length / 10)),
    )
    if (pending)
      ElMessage.warning(
        "论文和解析数据已删除，原件暂时被占用，系统将自动重试清理。",
      )
    else ElMessage.success(db.demo ? "已从本次演示中移除" : "论文已删除")
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    removing.value = false
  }
}
const getting = ref(false)
async function fetchPaper(p: Paper) {
  getting.value = true
  try {
    const { data } = await api.post<Saved>(
      "/papers/" + p.id + "/fetch",
      {},
      { timeout: 90000 },
    )
    ElMessage.info(data.message)
    await db.reload()
  } catch (error) {
    ElMessage.error(errorText(error))
  } finally {
    getting.value = false
  }
}
function navigate(path: string) {
  if (innerWidth <= 800) toggle.value = false
  active.value = ""
  router.push((db.demo ? "/demo" : "") + path)
}
const nav = computed(() => [
  { id: "", name: "我的论文", icon: LibraryBig, count: db.papers.length },
  { id: "recent", name: "最近阅读", icon: Clock3, count: recent.value.length },
  {
    id: "missing",
    name: "待补全文",
    icon: FileClock,
    count: db.papers.filter((x) => !x.current_version_id).length,
  },
])
const heading = computed(
  () =>
    section.value ||
    nav.value.find((n) => n.id === active.value)?.name ||
    project.value?.title ||
    "课题",
)
const recent = computed(() =>
  db.recent
    .map((id) => db.papers.find((x) => x.id === id && x.current_version_id))
    .filter((x): x is Paper => !!x),
)
const filtered = computed(() => {
  const text = query.value.toLowerCase()
  const items = (active.value === "recent" ? recent.value : db.papers).filter(
    (x) => {
      if (active.value === "missing" && x.current_version_id) return false
      if (
        active.value &&
        !["recent", "missing"].includes(active.value) &&
        !x.project_ids.includes(active.value)
      )
        return false
      return [x.title, x.authors, x.doi, x.year].some((v) =>
        String(v || "")
          .toLowerCase()
          .includes(text),
      )
    },
  )
  if (sort.value === "year") items.sort((a, b) => (b.year || 0) - (a.year || 0))
  else if (sort.value === "title")
    items.sort((a, b) => a.title.localeCompare(b.title, "zh"))
  else if (active.value !== "recent")
    items.sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
  return items
})
const rows = computed(() =>
  filtered.value.slice((page.value - 1) * 10, page.value * 10),
)
watch([active, query, sort], () => (page.value = 1))
watch(
  () => route.params.id,
  (id) => {
    if (!db.demo) active.value = String(id || "")
  },
)
function select(id: string) {
  active.value = id
  query.value = ""
  menu.value = ""
  if (innerWidth <= 800) toggle.value = false
  if (db.demo && section.value) router.push("/demo")
  if (!db.demo)
    router
      .push(
        id && !["missing", "recent"].includes(id)
          ? "/projects/" + id
          : "/library",
      )
      .then(() => {
        active.value = id
      })
}
function edit(action: string, x?: Paper) {
  focus.value = x
  menu.value = ""
  mode.value = action
}
const labels = {
  missing: "待补全文",
  pending: "待解析",
  processing: "解析中",
  ready: "已解析",
}
function state(p: Paper) {
  if (!p.current_version_id) return "missing"
  if (p.parse_state === "ready") return "ready"
  return ["queued", "uploading", "polling"].includes(p.parse_state || "")
    ? "processing"
    : "pending"
}
// 关掉阅读器后，继续跟踪后台解析直到结束。
let timer: number | undefined
let stopped = false
async function refreshStatus(p: Paper) {
  if (!p.current_version_id || db.demo) return
  try {
    const { data } = await api.get<{ state: string }>(
      "/versions/" + p.current_version_id + "/parse",
      { params: { status_only: true } },
    )
    if (!stopped && db.papers.includes(p)) p.parse_state = data.state
  } catch {
    /* 暂时保留上次状态，等待下次刷新。 */
  }
}
async function poll() {
  if (!reader.value && !document.hidden && !section.value)
    await Promise.all(
      rows.value.filter((p) => state(p) === "processing").map(refreshStatus),
    )
  if (!stopped) timer = window.setTimeout(poll, 3500)
}
watch(reader, (current, old) => {
  if (!current && old) void refreshStatus(old.paper)
})
function openFragment(paper: Paper, initialPage: number, initialBox: number[] | null) {
  read(paper)
  if (reader.value) Object.assign(reader.value, { initialPage, initialBox })
}
function read(paper: Paper) {
  const version = paper.current_version_id
  mode.value = ""
  if (!version) {
    edit("version", paper)
    return
  }
  db.remember(paper.id)
  reader.value = { paper, version }
}
function key(e: KeyboardEvent) {
  if (e.key === "Escape") {
    reader.value = undefined
    menu.value = ""
    if (innerWidth <= 800) toggle.value = false
  }
  if (
    (e.ctrlKey || e.metaKey) &&
    e.key === "k" &&
    !reader.value &&
    !mode.value
  ) {
    e.preventDefault()
    input.value?.focus()
  }
}
async function leave() {
  lockAll()
  if (!db.demo) {
    try {
      await api.post("/auth/logout")
    } catch {
      ElMessage.error("退出未完成，请检查连接后重试")
      return
    }
    sessionStorage.setItem("session", "")
  }
  db.$reset()
  await router.replace("/")
}
onMounted(() => {
  db.$reset()
  if (route.path.startsWith("/demo")) initDemo(db)
  else db.reload()
  if (!db.demo) void poll()
  window.addEventListener("keydown", key)
})
onBeforeUnmount(() => {
  stopped = true
  window.clearTimeout(timer)
  window.removeEventListener("keydown", key)
  lockAll()
})
const tone = (id: string) =>
  "tone" + (db.projects.findIndex((p) => p.id === id) % 4)
</script>
<template>
  <div class="shell" :class="{ toggle }" @click="menu = ''">
    <button
      v-if="toggle"
      class="veil"
      aria-label="关闭侧栏"
      @click="toggle = false"
    ></button>
    <aside>
      <div class="brand"><img src="/leaf.svg" alt="" />研页</div>
      <div class="sidebody">
        <h3>工作台</h3>
        <button
          class="nav"
          :class="{ selected: section === '论文检索' }"
          @click="navigate('/search')"
        >
          <Telescope />论文检索
        </button>
        <button
          v-for="n in nav"
          class="nav"
          :class="{ selected: !section && active === n.id }"
          :key="n.id"
          @click="select(n.id)"
        >
          <component :is="n.icon" />{{ n.name }}<small>{{ n.count }}</small>
        </button>
        <h3>
          研究课题<button
            class="icon"
            aria-label="新建课题"
            title="新建课题"
            @click="edit('project')"
          >
            <Plus />
          </button>
        </h3>
        <button
          v-for="p in db.projects"
          :key="p.id"
          class="nav"
          :class="{ selected: active === p.id }"
          @click="select(p.id)"
        >
          <Folder :class="tone(p.id)" fill="currentColor" /><span
            class="truncate"
            >{{ p.title }}</span
          ><small>{{
            db.papers.filter((x) => x.project_ids.includes(p.id)).length
          }}</small>
        </button>
        <button v-if="!db.projects.length" class="nav" @click="edit('project')">
          <FolderPlus />新建课题
        </button>
      </div>
      <button
        v-if="!db.demo"
        class="nav"
        :class="{ selected: section === '任务中心' }"
        @click="navigate('/tasks')"
      >
        <ListChecks />任务中心<small v-if="unread">{{ unread }}</small>
      </button>
      <button
        class="nav"
        :class="{ selected: section === '模型设置' }"
        @click="navigate('/settings')"
      >
        <SlidersHorizontal />模型设置
      </button>
      <button v-if="db.user" class="space" @click="edit('storage')">
        <span class="flex items-center gap-2"
          ><HardDrive />文件空间<ChevronRight class="ml-auto"
        /></span>
        <progress :value="db.user.used_bytes" :max="db.user.limit_bytes" />
        {{ mb(db.user.used_bytes) }} / {{ mb(db.user.limit_bytes) }}
      </button>
    </aside>
    <div class="workspace">
      <header>
        <button class="icon" aria-label="切换侧栏" @click="toggle = !toggle">
          <PanelLeft />
        </button>
        <span class="crumb">{{
          project ? "研究课题" : "工作台"
        }}</span><ChevronRight class="crumb" />
        <strong class="truncate">{{ heading }}</strong>
        <span class="flex-1" />
        <span v-if="db.demo" class="demo">演示模式</span>
        <button
          class="avatar"
          aria-label="个人中心"
          title="个人中心"
          @click="edit('profile')"
        >
          {{ (db.user?.nickname || db.user?.username || "研").slice(0, 1) }}
        </button>
        <span class="username truncate">{{
          db.user?.nickname || db.user?.username
        }}</span>
        <button
          class="icon"
          :title="db.demo ? '退出演示' : '退出登录'"
          aria-label="退出"
          @click="leave"
        >
          <LogOut />
        </button>
      </header>
      <TaskCenter
        v-if="!db.demo && db.user"
        :key="db.user.id + taskRefresh"
        :active="section === '任务中心'"
        @unread="unread = $event"
      />
      <KeepAlive>
        <Discover
          v-if="section === '论文检索' && db.user"
          @settings="navigate('/settings')"
        />
      </KeepAlive>
      <ModelSettings
        v-if="section === '模型设置' && db.user"
        @search="navigate('/search')"
      />
      <main v-if="section && !db.user" class="empty">
        {{ db.loading ? "加载中…" : "账户加载失败" }}
        <button v-if="!db.loading" @click="db.reload()">重新加载</button>
      </main>
      <Research v-if="project && db.user && /\/(compare|ideas)$/.test(route.path)" :key="project.id" :project="project" :user="db.user.id" :papers="db.papers.filter(p=>p.project_ids.includes(active))" @open="reader=$event" />
      <Writing @open="reader=$event" v-else-if="project && db.user && route.path.endsWith('/writing')" :key="project.id" :project="project" :papers="db.papers.filter(p=>p.project_ids.includes(active))" />
      <main v-else-if="!section">
        <section class="heading">
          <h1>
            {{ heading
            }}<small
              >{{
                active === "recent"
                  ? recent.length
                  : (nav.find((n) => n.id === active)?.count ??
                    db.papers.filter((p) => p.project_ids.includes(active))
                      .length)
              }}
              篇</small
            >
          </h1>
          <div class="flex gap-2 flex-wrap">
            <button v-if="project && !db.demo" class="outline-btn" @click="router.push('/projects/'+project.id+'/compare')">文献对比与创新</button>
            <button v-if="project" class="outline-btn" @click="edit('add')">
              <Link2 />关联论文
            </button>
            <button class="outline-btn" @click="edit('record')">
              <FilePlus2 />收藏题录
            </button>
            <button class="primary" @click="edit('upload')">
              <Upload />上传 PDF
            </button>
          </div>
        </section>
        <p v-if="!active" class="mt-3 text-sm text-slate-500">
          这里汇集了你上传的 PDF、收藏的题录和从检索结果保存的论文。PDF 解析完成后会自动加入全文检索。
        </p>
        <p v-if="project?.goal" class="mt-3">{{ project.goal }}</p>
        <router-link v-if="project && !db.demo" class="writing-portal" :to="'/projects/'+project.id+'/writing'">
          <PenLine />
          <div><strong>文稿与材料</strong><span>选择研究方向，整理研究材料，生成与编辑大纲</span></div>
          <b>进入写作台 <ChevronRight /></b>
        </router-link>
        <section v-if="!active && recent.length && !query" class="recent">
          <button class="subhead" @click="shelf = !shelf">
            <Clock3 />最近阅读<ChevronDown :class="{ rotate: !shelf }" />
          </button>
          <div v-if="shelf" class="shelf">
            <button
              v-for="(p, i) in recent.slice(0, 3)"
              :key="p.id"
              class="book"
              @click="read(p)"
            >
              <div class="cover" :class="'paper' + i">
                <Sample
                  v-if="db.demo && !db.files.has(p.current_version_id!)"
                  :paper="p"
                />
                <BookOpen v-else />
              </div>
              <div class="min-w-0">
                <b>{{ p.title }}</b><small>{{
                  p.authors || "作者待补录"
                }}</small
                ><span><BookOpen />继续阅读</span>
              </div>
            </button>
          </div>
        </section>
        <section class="toolbar">
          <div class="search">
            <Search /><input
              ref="input"
              type="search"
              placeholder="搜索标题、作者或 DOI"
              v-model.trim="query"
              aria-label="搜索论文"
            /><kbd v-if="!query">Ctrl K</kbd>
          </div>
          <KnowledgeSearch v-if="!db.demo" @open="openFragment" />
          <label class="sort"
            ><ArrowDownWideNarrow /><select v-model="sort" aria-label="排序">
              <option value="new">
                {{ active === "recent" ? "最近阅读" : "最近添加" }}
              </option>
              <option value="year">发表年份</option>
              <option value="title">标题顺序</option>
            </select></label
          >
        </section>
        <section class="tablebox">
          <div class="line labels">
            <span>论文信息</span><span>所属课题</span><span>全文状态</span
            ><span>添加日期</span><span>操作</span>
          </div>
          <div class="line row" v-for="(p, i) in rows" :key="p.id">
            <button class="papername" @click="read(p)">
              <span v-if="p.current_version_id" class="pdf"
                ><FileText />PDF</span
              ><span v-else class="pdf empty-icon"><Files /></span>
              <div class="min-w-0">
                <strong :title="p.title">{{ p.title }}</strong><small>{{
                  [p.authors || "作者待补录", p.year, p.venue]
                    .filter(Boolean)
                    .join("　·　")
                }}</small>
              </div>
            </button>
            <div class="tags">
              <button
                v-if="p.project_ids.length"
                class="tag"
                :class="tone(p.project_ids[0])"
                @click="select(p.project_ids[0])"
              >
                {{ db.projects.find((x) => x.id === p.project_ids[0])?.title }}
              </button>
              <span v-else>—</span>
              <span
                v-if="p.project_ids.length > 1"
                :title="
                  db.projects
                    .filter((x) => p.project_ids.includes(x.id))
                    .map((x) => x.title)
                    .join('、')
                "
                >+{{ p.project_ids.length - 1 }}</span
              >
            </div>
            <button class="status" :class="state(p)" @click="read(p)">
              {{ labels[state(p)] }}
            </button>
            <time>{{
              new Date(p.created_at).toLocaleDateString("sv-SE")
            }}</time>
            <div class="relative">
              <button
                class="icon"
                aria-label="论文操作"
                @click.stop="menu = menu === p.id ? '' : p.id"
              >
                <Ellipsis />
              </button>
              <div
                class="pop"
                :class="{ up: i > 3 && i > rows.length - 4 }"
                v-if="menu === p.id"
              >
                <button @click="edit('link', p)"><Link2 />关联课题</button>
                <button
                  v-if="p.links?.length || p.abstract"
                  @click="sourceInfo = p"
                >
                  <ExternalLink />摘要与来源
                </button>
                <button
                  v-if="p.can_fetch && !p.current_version_id"
                  :disabled="getting"
                  @click="fetchPaper(p)"
                >
                  <Download />获取全文
                </button>
                <button @click="edit('edit', p)"><PenLine />编辑题录</button>
                <button
                  v-if="!p.current_version_id"
                  @click="edit('version', p)"
                >
                  <Upload />补传 PDF
                </button>
                <button class="delete-paper" @click="deleting = p">
                  <Trash2 />删除论文
                </button>
              </div>
            </div>
          </div>
          <div v-if="!rows.length" class="empty">
            <LibraryBig />
            <span>{{
              db.loading
                ? "加载中…"
                : !db.user
                  ? "暂时无法获取论文库"
                  : query
                    ? "没有匹配的论文"
                    : active === "recent"
                      ? "打开全文后可在这里继续阅读"
                      : active === "missing"
                        ? "暂无待补全文的题录"
                        : "这里还没有论文"
            }}</span>
            <button v-if="!db.user && !db.loading" @click="db.reload()">
              重新加载
            </button>
            <button v-if="query" @click="query = ''">清空搜索</button>
            <button v-if="project && !query" @click="edit('add')">
              从论文库关联
            </button>
          </div>
        </section>
        <div class="pager" v-if="filtered.length > 10">
          <button :disabled="page === 1" aria-label="上一页" @click="page--">
            <ChevronLeft />
          </button>
          {{ page }} / {{ Math.ceil(filtered.length / 10) }}
          <button
            :disabled="page * 10 >= filtered.length"
            aria-label="下一页"
            @click="page++"
          >
            <ChevronRight />
          </button>
        </div>
      </main>
    </div>
    <Editor
      v-if="mode"
      :mode="mode"
      :paper="focus"
      :project="project?.id || ''"
      @close="mode = ''"
      @select="select"
    />
    <ElDialog
      :model-value="!!deleting"
      title="删除论文？"
      width="min(460px,94vw)"
      align-center
      :show-close="!removing"
      :close-on-click-modal="false"
      :close-on-press-escape="!removing"
      @close="deleting = undefined"
    >
      <template v-if="deleting">
        <strong class="wrap-anywhere">{{ deleting.title }}</strong>
        <p class="mt-3 leading-6" v-if="db.demo">
          仅从本次演示中移除这篇论文。
        </p>
        <template v-else>
          <p class="mt-3 leading-6">
            这篇论文将从个人库和所有关联课题中永久删除，课题本身会保留。已有文稿保留题录与引用编号，写作助手将无法再检索该论文原文。若引用它的文稿还有章节未写完，删除后该文稿将无法继续生成，只能编辑或导出已完成内容。
          </p>
          <p v-if="deleting.current_version_id" class="mt-2 leading-6">
            解析与翻译任务、解析结果和译文会一并删除。若没有其他论文共用这份 PDF，原件也会删除。
          </p>
          <p v-if="state(deleting) === 'processing'" class="mt-2 leading-6">
            已发送给 MinerU 的文件无法撤回。
          </p>
          <p class="mt-3 text-red-700">删除后无法恢复。</p>
        </template>
      </template>
      <template #footer>
        <div class="flex justify-end gap-3">
          <button
            class="outline-btn"
            :disabled="removing"
            @click="deleting = undefined"
          >
            取消
          </button>
          <button
            class="primary confirm-delete"
            :disabled="removing"
            @click="confirmDelete"
          >
            {{ removing ? "删除中…" : "确认删除" }}
          </button>
        </div>
      </template>
    </ElDialog>
    <Reader v-if="reader" v-bind="reader" @close="reader = undefined" />
    <ElDialog
      :model-value="!!sourceInfo"
      title="摘要与来源"
      width="min(620px,94vw)"
      @close="sourceInfo = undefined"
    >
      <template v-if="sourceInfo">
        <b>{{ sourceInfo.title }}</b>
        <p class="my-4 leading-7 wrap-anywhere">
          {{ sourceInfo.abstract || "未提供摘要" }}
        </p>
        <a
          v-for="url in sourceInfo.links?.filter((link) => publicLink(link))"
          :key="url"
          class="flex items-center gap-2 my-2 text-teal-800 wrap-anywhere"
          target="_blank"
          rel="noopener noreferrer"
          :href="publicLink(url)"
          >{{ host(url) }}<ExternalLink
        /></a>
      </template>
    </ElDialog>
  </div>
</template>
