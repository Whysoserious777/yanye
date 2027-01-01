<script setup lang="ts">
import { ref } from "vue"
import { api, errorText } from "../app/data"
import type { Results } from "../app/discover"
const query = ref("")
const results = ref<Results>()
const busy = ref(false)
const error = ref("")
const searched = ref("")
async function lookup() {
  if (busy.value || !query.value.trim()) return
  busy.value = true
  error.value = ""
  results.value = undefined
  searched.value = query.value.trim()
  try {
    results.value = (
      await api.post<Results>(
        "/search",
        { query: searched.value, limit: 10 },
        { timeout: 65000 },
      )
    ).data
  } catch (e) {
    error.value = errorText(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <details class="lookup">
    <summary>联网检索 · 扩展查找相似研究</summary>
    <p>
      仅向 OpenAlex 和 arXiv
      发送下方检索词。结果供核对，未命中不能证明首创。不会自动加入文稿。
    </p>
    <div class="query">
      <input
        v-model="query"
        maxlength="240"
        aria-label="相似研究检索词"
        placeholder="方法名、关键变量或英文关键词"
        @keydown.enter.prevent="lookup"
      /><button type="button" :disabled="busy || !query.trim()" @click="lookup">
        {{ busy ? "正在检索…" : "查找相似研究" }}
      </button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="results">
      <p aria-live="polite">
        「{{ searched }}」找到 {{ results.items.length }} 篇候选论文
      </p>
      <small v-for="s in results.statuses" :key="s.source"
        >{{ s.source }} · {{ s.message || s.status }}
      </small>
      <details v-for="h in results.items" :key="h.source + h.source_id">
        <summary>{{ h.title }} · {{ h.year || "年份未知" }}</summary>
        <p>{{ h.abstract || "暂无摘要" }}</p>
        <a
          v-if="h.landing_url && /^https?:\/\//i.test(h.landing_url)"
          :href="h.landing_url"
          target="_blank"
          rel="noopener noreferrer"
          >查看来源</a
        >
      </details>
    </template>
  </details>
</template>
<style scoped>
.lookup {
  overflow-wrap: anywhere;
  font-size: 14px;
}
.query {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.query input {
  min-width: 0;
  flex: 1 1 200px;
}
summary {
  cursor: pointer;
  padding: 8px 0;
}
</style>
