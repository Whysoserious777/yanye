<script setup lang="ts">
import { ref } from "vue"
import "element-plus/es/components/button/style/css"
import { ElDialog, ElButton, ElMessage, ElMessageBox } from "element-plus"
import { api, errorText } from "../app/data"
import { readSettings, withModel } from "../app/models"
import type { FrontMatter, Catalog } from "./documentBlocks"

const props = defineProps<{
  catalog: Catalog
  user: string
  base: string
  disabled: boolean
  complete: boolean
}>()
const emit = defineEmits<{ busy: [value: boolean]; changed: [] }>()
const initial = {
  zh: "",
  en: "",
  zh_keywords: "",
  en_keywords: "",
  ...props.catalog.front_matter,
}
const form = ref({ ...initial })
const open = ref(false)
const working = ref(false)
const referenceId = ref("")
const citation = ref({ author: "", title: "", journal: "", year: 0 })
const config = { headers: { "If-Match": String(props.catalog.version) } }
const url = props.base + "/abstracts"
function show(id = "") {
  referenceId.value = id
  const ref = props.catalog.references[id]
  citation.value = {
    author: ref?.author || "",
    title: ref?.title || "",
    journal: ref?.journal || "",
    year: ref?.year || 0,
  }
  form.value = { ...initial }
  open.value = true
  emit("busy", true)
}
async function run(generate: boolean) {
  if (working.value) return
  working.value = true
  try {
    if (generate) {
      await ElMessageBox.confirm(
        "将向当前写作模型发送标题和已保存的全文，调用一次模型。生成结果会填入本窗口，保存后才用于导出。",
        "生成双语摘要与关键词",
      )
      const { data: p } = await api.post(url + "/preview", {}, config)
      const profile = (await readSettings(props.user)).items.find(
        (x) => x.id === p.profile_id && x.revision === p.revision,
      )
      if (!profile) throw new Error("写作模型已变化，请检查设置")
      form.value = await withModel<FrontMatter>(
        props.user,
        profile,
        url + "/generate",
        { confirmed: true, preview_id: p.preview_id },
        200000,
        props.catalog.version,
      )
      return
    }
    if (referenceId.value)
      await api.put(
        props.base + "/references/" + referenceId.value,
        citation.value,
        config,
      )
    else await api.put(url, form.value, config)
    emit("busy", false)
    open.value = false
    emit("changed")
    ElMessage.success("已保存到文稿")
  } catch (e) {
    if (e !== "cancel" && e !== "close") ElMessage.error(errorText(e))
  } finally {
    working.value = false
  }
}
</script>
<template>
  <section class="summary-tools">
    <div v-for="id in catalog.detached" :key="id">
      {{ catalog.references[id]?.title || "题录缺失 · " + id.slice(0, 8) }} ·
      原文已移除，无法检索
      <button type="button" :disabled="disabled" @click="show(id)">
        补录题录
      </button>
    </div>
    <button type="button" :disabled="disabled" @click="show()">
      摘要与关键词
    </button>
    <small>{{
      initial.zh || initial.en
        ? "已保存，导出前请核对与正文是否一致"
        : "未填写，导出时将略过摘要"
    }}</small>
    <el-dialog
      v-model="open"
      append-to-body
      :title="referenceId ? '补录本稿题录' : '摘要与关键词'"
      width="min(900px, 94vw)"
      :close-on-click-modal="false"
      :close-on-press-escape="!working"
      :show-close="!working"
      @closed="emit('busy', false)"
    >
      <fieldset :disabled="working" class="summary-fields">
        <template v-if="referenceId">
          <label>标题<input v-model="citation.title" maxlength="1000" /></label>
          <label
            >作者<input v-model="citation.author" maxlength="2000"
          /></label>
          <label
            >年份<input
              type="number"
              v-model.number="citation.year"
              min="1"
              max="9999"
          /></label>
          <label
            >期刊或会议<input v-model="citation.journal" maxlength="500"
          /></label>
        </template>
        <template v-else>
          <label
            >中文摘要<textarea rows="6" v-model="form.zh" maxlength="6000" />
          </label>
          <label
            >关键词<input
              v-model="form.zh_keywords"
              maxlength="500"
              placeholder="使用分号分隔"
          /></label>
          <label
            >Abstract<textarea rows="6" v-model="form.en" maxlength="6000" />
          </label>
          <label
            >Keywords<input v-model="form.en_keywords" maxlength="500"
          /></label>
        </template>
      </fieldset>
      <template #footer>
        <el-button
          v-if="!referenceId"
          :disabled="working || !complete"
          @click="run(true)"
          >{{ complete ? "根据全文生成" : "全部章节完成后可生成" }}</el-button
        >
        <el-button :disabled="working" @click="open = false">取消</el-button>
        <el-button type="primary" :loading="working" @click="run(false)"
          >保存到文稿</el-button
        >
      </template>
    </el-dialog>
  </section>
</template>
<style scoped>
.summary-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin: 12px 0;
}
.summary-tools div {
  width: 100%;
  color: #92400e;
}
.summary-fields {
  border: 0;
  padding: 0;
  display: grid;
  gap: 14px;
  min-width: 0;
  max-height: 58vh;
  overflow: auto;
}
label {
  display: grid;
  gap: 5px;
  font-weight: 600;
}
input,
textarea {
  font: inherit;
  font-weight: 400;
  line-height: 1.6;
  width: 100%;
  border: 1px solid #b8c5d0;
  border-radius: 6px;
  padding: 8px;
  box-sizing: border-box;
  resize: vertical;
}
</style>
