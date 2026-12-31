<script setup lang="ts">
import { ref } from "vue"
import { ElDialog } from "element-plus"
import { api, errorText, useLibrary, type Paper } from "../app/data"

type Fragment = {
  version_id: string
  text: string
  page_no: number | null
  section_path: string | null
  bbox: number[] | null
}
const emit = defineEmits<{
  open: [paper: Paper, page: number, box: number[] | null]
}>()
const db = useLibrary()
const visible = ref(false),
  busy = ref(false),
  query = ref(""),
  notice = ref("")
const results = ref<Fragment[]>([])
const paper = (f: Fragment) =>
  db.papers.find((p) => p.current_version_id === f.version_id)
function open(f: Fragment) {
  const item = paper(f)
  if (!item) return
  visible.value = false
  emit("open", item, f.page_no || 1, f.bbox)
}
async function search() {
  if (!query.value || busy.value) return
  busy.value = true
  results.value = []
  notice.value = ""
  try {
    const { data } = await api.post<{ items: Fragment[]; indexed: number }>(
      "/knowledge/search",
      { query: query.value },
    )
    results.value = data.items
    if (!data.items.length)
      notice.value = data.indexed
        ? "没有找到匹配片段"
        : "暂无可检索的全文。请在阅读页解析 PDF，已解析的论文可在任务中心查看处理进度。"
  } catch (e) {
    notice.value = errorText(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <button class="outline-btn whitespace-nowrap" @click="visible = true">
    全文检索
  </button>
  <ElDialog
    v-model="visible"
    title="搜索我的论文全文"
    width="min(640px, 94vw)"
    append-to-body
  >
    <p>搜索「我的论文」中已处理完成的全文，点击片段打开原文。</p>
    <form class="flex gap-2 my-4" @submit.prevent="search">
      <input
        class="flex-1 min-w-0 border rounded px-3"
        v-model.trim="query"
        maxlength="1000"
        placeholder="输入研究问题或关键词"
        :disabled="busy"
      />
      <button class="primary" :disabled="busy || !query">
        {{ busy ? "检索中…" : "检索" }}
      </button>
    </form>
    <p role="status">{{ notice }}</p>
    <button
      v-for="(f, i) in results"
      :key="i"
      class="fragment"
      @click="open(f)"
      :disabled="!paper(f)"
    >
      <strong
        >{{ paper(f)?.title || "请刷新论文库" }} ·
        {{ f.page_no ? "第 " + f.page_no + " 页" : "页码未知" }}</strong
      >
      <small>{{ f.section_path }}</small>{{ f.text }}
    </button>
  </ElDialog>
</template>
<style scoped>
.fragment {
  display: block;
  width: 100%;
  height: auto;
  white-space: normal;
  text-align: left;
  line-height: 1.7;
  padding: 14px 10px;
  border-top: 1px solid #dde4e9;
  overflow-wrap: anywhere;
}
.fragment:hover {
  background: #f2f7fa;
}
.fragment strong,
.fragment small {
  display: block;
  color: #245b67;
}
</style>
