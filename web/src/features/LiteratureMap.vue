<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Map as MapIcon, ChevronDown } from "lucide-vue-next"
import { api, errorText, type Paper } from "../app/data"

type Topic = {
  id: string
  label: string
  papers: number[]
  years: number[]
  methods: Record<string, number>
}
type Overview = {
  count: number
  years: number[]
  missing: number
  topics: Topic[]
}
const props = defineProps<{
  project: string
  selected: string[]
  papers: Paper[]
}>()
const emit = defineEmits<{ open: [version: string, page: null] }>()
const open = ref(false),
  loading = ref(false),
  error = ref(""),
  tree = ref<Overview>()
const active = ref("")
const sources = computed(() => new Map(props.papers.map((p) => [p.id, p])))
const paper = (n: number) => sources.value.get(props.selected[n - 1])
const topic = computed(() =>
  tree.value?.topics.find((t) => t.id === active.value),
)
const years = (values: number[]) =>
  values.length ? [...new Set(values)].join("–") : "年份未知"
watch(
  () => [
    open.value,
    props.project,
    props.selected.join(),
    props.papers.map((p) => p.updated_at).join(),
  ],
  (_, __, cleanup) => {
    tree.value = undefined
    error.value = ""
    if (!open.value || !props.selected.length) return
    loading.value = true
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const { data } = await api.post<Overview>(
          "/projects/" + props.project + "/literature-map",
          { papers: props.selected },
          { signal: controller.signal },
        )
        if (controller.signal.aborted) return
        tree.value = data
        active.value = data.topics[0]?.id ?? ""
      } catch (e) {
        if (!controller.signal.aborted) error.value = errorText(e)
      } finally {
        if (!controller.signal.aborted) loading.value = false
      }
    }, 180)
    cleanup(() => {
      window.clearTimeout(timer)
      controller.abort()
    })
  },
)
</script>
<template>
  <section class="literature">
    <button
      class="toggle"
      type="button"
      @click="open = !open"
      :aria-expanded="open"
    >
      <MapIcon :size="17" /> 文献地图
      <span v-if="tree">{{ tree.count }} 篇 · {{ years(tree.years) }}</span>
      <ChevronDown class="arrow" :size="16" />
    </button>
    <div v-if="open" class="inner">
      <p v-if="loading" role="status">正在整理选文…</p>
      <p v-else-if="error" role="alert">{{ error }}</p>
      <template v-else-if="tree">
        <p>
          按题名和摘要归组，一篇可属于多个主题。方法仅为关键词线索。可在选题对话中输入“地图 T1 有哪些研究空白？”优先检索该组。<span
            v-if="tree.missing"
            >{{ tree.missing }} 篇缺少摘要。</span
          >
        </p>
        <div class="topics">
          <button
            v-for="t in tree.topics"
            :key="t.id"
            type="button"
            :aria-pressed="active === t.id"
            @click="active = t.id"
          >
            {{ t.id }} · {{ t.label }} <b>{{ t.papers.length }}</b>
          </button>
        </div>
        <template v-if="topic">
          <p class="metadata">
            {{ years(topic.years) }}
            <span v-for="(count, method) in topic.methods" :key="method">
              · {{ method }} {{ count }} 篇</span
            >
          </p>
          <ol>
            <li v-for="n in topic.papers" :key="n">
              <span>[{{ n }}]</span>
              <button
                v-if="paper(n)?.current_version_id"
                type="button"
                @click="emit('open', paper(n)!.current_version_id!, null)"
              >
                {{ paper(n)?.title }}
              </button>
              <span v-else>{{ paper(n)?.title || "请刷新选文" }}</span>
              <small>{{ paper(n)?.year || "—" }}</small>
            </li>
          </ol>
        </template>
      </template>
    </div>
  </section>
</template>
<style scoped>
.literature {
  background: #f5faf8;
  border: 1px solid #d7e6e0;
  border-radius: 12px;
  margin: 12px 0;
  color: #28423a;
  overflow-wrap: anywhere;
}
button {
  text-align: left;
  color: #176859;
  font-weight: 550;
}
.toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 13px 14px;
  width: 100%;
  font-weight: 650;
}
.toggle span,
small,
p {
  color: #526b63;
  font-size: 13px;
  font-weight: 400;
}
.arrow {
  margin-left: auto;
}
[aria-expanded="true"] .arrow {
  transform: rotate(180deg);
}
.inner {
  padding: 0 14px 12px;
}
p {
  line-height: 1.6;
  margin: 0 0 12px;
}
.topics {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.topics button {
  border: 1px solid #d3e3dd;
  background: white;
  padding: 6px 10px;
  border-radius: 9px;
  font-size: 13px;
  max-width: 100%;
}
.topics button[aria-pressed="true"] {
  background: #176859;
  color: white;
  border-color: #176859;
}
b {
  margin-left: 5px;
}
.metadata {
  margin: 14px 0 5px;
}
ol {
  margin: 0;
  padding: 0;
  max-height: 310px;
  overflow: auto;
}
li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 9px;
  line-height: 1.5;
  font-size: 14px;
  padding: 9px 2px;
  border-top: 1px solid #dfeae6;
}
li button:hover {
  text-decoration: underline;
}
</style>
