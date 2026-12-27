<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from "vue"
import { ElDialog, ElMessage } from "element-plus"
import {
  LockKeyhole,
  Plus,
  SlidersHorizontal,
  ShieldCheck,
  Settings2,
  ArrowLeft,
  Pencil,
  Trash2,
} from "lucide-vue-next"
import { api, errorText, useLibrary } from "../app/data"
import {
  configured,
  defaults,
  forgetKey,
  host,
  lockAll,
  openKey,
  readSettings,
  unlocked,
  withModel,
  type Profile,
  type Settings,
} from "../app/models"
defineEmits<{ search: [] }>()
const db = useLibrary(),
  user = db.user!.id
const roles = {
  controller: "主控",
  search: "检索扩词与筛选",
  reader: "阅读分析",
  innovation: "创新探索",
  writing: "写作",
  translation: "翻译",
}
const vendors = {
  deepseek: ["DeepSeek", "https://api.deepseek.com/v1"],
  openai: ["OpenAI", "https://api.openai.com/v1"],
  qwen: ["通义千问", "https://dashscope.aliyuncs.com/compatible-mode/v1"],
  custom: ["自定义 OpenAI 兼容接口", ""],
}
const fresh = () => ({
  name: "",
  provider: "deepseek" as keyof typeof vendors,
  base_url: vendors.deepseek[1],
  model: "",
})
const draft = ref(fresh())
function providerChanged() {
  draft.value.base_url = vendors[draft.value.provider][1]
}
const state = ref(defaults()),
  ready = ref(false),
  busy = ref(false),
  notice = ref(""),
  storageWarning = ref("")
const saved = ref<string[]>([])
const available = computed(() => state.value.items.filter((p) => p.tested))
const modal = ref<"" | "create" | "edit" | "key" | "unlock" | "test">(""),
  target = ref<Profile>()
const titles = {
  create: "新建配置",
  edit: "编辑配置",
  key: "设置本机密钥",
  unlock: "解锁本机密钥",
  test: "测试连接",
}
const secretField = ref<HTMLInputElement>(),
  phraseField = ref<HTMLInputElement>()
function clearFields() {
  if (secretField.value) secretField.value.value = ""
  if (phraseField.value) phraseField.value.value = ""
}
function show(action: typeof modal.value, p?: Profile) {
  clearFields()
  target.value = p
  notice.value = ""
  if (action === "create") draft.value = fresh()
  else if (action === "edit" && p)
    draft.value = {
      name: p.name,
      provider: p.provider as keyof typeof vendors,
      base_url: p.base_url,
      model: p.model,
    }
  modal.value = action
}
async function run(fn: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  notice.value = ""
  try {
    await fn()
  } catch (e) {
    notice.value = errorText(e)
  } finally {
    busy.value = false
  }
}
function load() {
  run(async () => {
    if (!db.demo) {
      state.value = await readSettings()
      try {
        const keys = await Promise.all(
          state.value.items.map(async (p) =>
            (await configured(user, p)) ? p.id : "",
          ),
        )
        saved.value = keys.filter(Boolean)
      } catch (e) {
        storageWarning.value = errorText(e)
      }
    } else {
      state.value.items = [
        {
          id: "demo",
          name: "文献研究",
          provider: "openai",
          base_url: vendors.openai[1],
          model: "示例模型",
          tested: true,
          revision: 1,
        },
      ]
      state.value.main_profile_id = "demo"
    }
    ready.value = true
  })
}
onMounted(load)
onBeforeUnmount(clearFields)
function commit() {
  run(async () => {
    const { main_profile_id, bindings, fee_mode, threshold } = state.value
    const filtered = Object.fromEntries(
      Object.entries(bindings).filter(([, id]) => id),
    )
    state.value = (
      await api.put<Settings>("/models/settings", {
        main_profile_id,
        bindings: filtered,
        fee_mode,
        threshold,
      })
    ).data
    ElMessage.success("模型与费用偏好已保存")
  })
}
function inUse(p: Profile) {
  return (
    state.value.main_profile_id === p.id ||
    Object.values(state.value.bindings).includes(p.id)
  )
}
function removeProfile(p: Profile) {
  if (busy.value || inUse(p)) return
  if (!window.confirm(`确定删除模型配置“${p.name}”吗？`)) return
  void run(async () => {
    await api.delete("/models/" + p.id, {
      params: { revision: p.revision },
    })
    state.value.items = state.value.items.filter((x) => x.id !== p.id)
    saved.value = saved.value.filter((x) => x !== p.id)
    try {
      await forgetKey(user, p)
    } catch {
      // 服务端配置已删除；残留的本机密文无法再通过旧绑定使用。
    }
    ElMessage.success("模型配置已删除")
  })
}
function act() {
  run(async () => {
    if (modal.value === "create") {
      const { data } = await api.post<Profile>("/models", draft.value)
      state.value.items.push(data)
      show("key", data)
      return
    }
    const p = target.value!
    if (modal.value === "edit") {
      const { data } = await api.patch<Profile>("/models/" + p.id, {
        ...draft.value,
        revision: p.revision,
      })
      state.value.items = state.value.items.map((x) =>
        x.id === p.id ? data : x,
      )
      saved.value = saved.value.filter((x) => x !== p.id)
      try {
        await forgetKey(user, p)
      } catch {
        // 服务端配置已更新；旧版本的本机密文不再匹配新绑定。
      }
      ElMessage.success("配置已更新，请重新设置密钥并测试连接")
      show("")
      return
    }
    if (modal.value === "test") {
      const data = await withModel<Profile>(
        user,
        p,
        "/models/" + p.id + "/test",
        { revision: p.revision },
      )
      state.value.items = state.value.items.map((x) =>
        x.id === p.id ? data : x,
      )
      ElMessage.success("连接成功，可在偏好中选择该模型")
    } else {
      const secret =
        modal.value === "key" ? secretField.value!.value.trim() : undefined
      const phrase = phraseField.value!.value
      clearFields()
      if (modal.value === "key" && !secret)
        throw new Error("请输入有效的 API Key")
      await openKey(user, p, phrase, secret)
      if (!saved.value.includes(p.id)) saved.value.push(p.id)
      ElMessage.success("本机密钥已解锁")
    }
    show("")
  })
}
</script>
<template>
  <main class="preferences">
    <section class="heading">
      <h1>模型设置</h1>
      <button class="outline-btn" @click="$emit('search')">
        <ArrowLeft />返回论文检索
      </button>
    </section>
    <p class="explain">
      {{
        db.demo
          ? "演示配置仅供浏览，请登录后设置自己的模型。"
          : "关键词检索和阅读免费使用。智能扩词与筛选由你的模型服务商计费。"
      }}
    </p>
    <p v-if="notice && !modal" role="alert" class="error">{{ notice }}</p>
    <p v-if="storageWarning" role="alert" class="error">{{ storageWarning }}</p>
    <div v-if="!ready" class="empty">
      {{ busy ? "正在读取配置…" : ""
      }}<button v-if="!busy" @click="load">重新加载</button>
    </div>
    <div v-else class="settings-grid">
      <section>
        <div class="heading">
          <h2><ShieldCheck />模型配置</h2>
          <button
            class="primary"
            :disabled="busy || db.demo"
            @click="show('create')"
          >
            <Plus />新建配置
          </button>
        </div>
        <div v-if="!state.items.length" class="setup">
          <strong>添加第一个模型</strong>
          <p>
            选择服务商并填写模型名称，再用独立口令在本机保存 API
            Key。连接测试通过后，就可以设置主模型了。
          </p>
        </div>
        <article v-for="p of state.items" :key="p.id">
          <div class="heading">
            <strong>{{ p.name }}</strong>
            <span class="status" :class="{ missing: !p.tested }">{{
              p.tested ? "测试已通过" : "待测试"
            }}</span>
            <span v-if="inUse(p)" class="status">使用中</span>
          </div>
          <p>{{ p.model }}</p>
          <small>{{ p.base_url }}</small>
          <div class="key-actions">
            <span
              ><LockKeyhole />{{
                unlocked(user, p)
                  ? "已解锁"
                  : saved.includes(p.id)
                    ? "已锁定"
                    : "本机未配置"
              }}</span
            >
            <button
              v-if="saved.includes(p.id) && !unlocked(user, p)"
              :disabled="busy"
              @click="show('unlock', p)"
            >
              解锁
            </button>
            <button :disabled="busy || db.demo" @click="show('key', p)">
              {{ saved.includes(p.id) ? "重设密钥" : "设置密钥" }}
            </button>
            <button
              :disabled="busy || !unlocked(user, p)"
              @click="show('test', p)"
            >
              测试连接
            </button>
            <button
              :disabled="busy || inUse(p)"
              :title="inUse(p) ? '请先在调用偏好中切换并保存' : undefined"
              @click="show('edit', p)"
            >
              <Pencil />编辑
            </button>
            <button
              :disabled="busy || inUse(p)"
              :title="inUse(p) ? '请先在调用偏好中切换并保存' : undefined"
              @click="removeProfile(p)"
            >
              <Trash2 />删除
            </button>
          </div>
        </article>
        <p class="explain">
          本机密钥加密保存在当前浏览器，闲置 30
          分钟自动锁定。编辑地址、模型或名称后会要求重新设置密钥并测试连接；正在使用的配置需先切换并保存。
        </p>
        <button
          v-if="state.items.some((p) => unlocked(user, p))"
          class="outline-btn"
          @click="lockAll"
        >
          <LockKeyhole />锁定全部密钥
        </button>
      </section>
      <form class="fields" @submit.prevent="commit">
        <h2><Settings2 />调用偏好</h2>
        <label
          >主模型
          <select v-model="state.main_profile_id">
            <option :value="null">暂不指定</option>
            <option v-for="p of available" :key="p.id" :value="p.id">
              {{ p.name }} · {{ p.model }}
            </option>
          </select>
        </label>
        <details>
          <summary>按任务指定模型</summary>
          <label v-for="(title, id) in roles" :key="id"
            >{{ title }}
            <select
              :value="state.bindings[id] || ''"
              @change="
                state.bindings[id] = ($event.target as HTMLSelectElement).value
              "
            >
              <option value="">继承主模型</option>
              <option v-for="p of available" :key="p.id" :value="p.id">
                {{ p.name }}
              </option>
            </select>
          </label>
        </details>
        <h2><SlidersHorizontal />费用提醒</h2>
        <label>
          <select v-model="state.fee_mode" aria-label="费用提醒">
            <option value="default">默认提醒</option>
            <option value="custom">自定义 Token 阈值</option>
            <option value="off">关闭提醒</option>
          </select>
        </label>
        <label v-if="state.fee_mode === 'custom'"
          >单次预计 Token 超过以下数值时提醒<input
            v-model.number="state.threshold"
            type="number"
            min="1"
            max="1000000000"
            required
        /></label>
        <small>{{
          state.fee_mode === "default"
            ? "全文翻译、论文整合、创新探索和整篇生成前提醒。扩词与筛选默认不弹窗。"
            : state.fee_mode === "custom"
              ? "按预计输入与输出总和判断，实际费用由服务商结算。"
              : "模型调用仍会产生费用。"
        }}</small>
        <button class="primary" :disabled="busy || db.demo">保存偏好</button>
      </form>
    </div>
    <ElDialog
      :model-value="!!modal"
      :title="modal ? titles[modal] : ''"
      width="min(480px,94vw)"
      :close-on-click-modal="false"
      :show-close="!busy"
      :close-on-press-escape="!busy"
      destroy-on-close
      @close="show('')"
    >
      <form
        v-if="modal"
        class="fields"
        autocomplete="off"
        @submit.prevent="act"
      >
        <template v-if="modal === 'create' || modal === 'edit'">
          <label
            >配置名称<input
              v-model.trim="draft.name"
              required
              maxlength="80"
              placeholder="例如，日常研究"
          /></label>
          <label
            >服务商<select v-model="draft.provider" @change="providerChanged">
              <option v-for="(vendor, id) in vendors" :key="id" :value="id">
                {{ vendor[0] }}
              </option>
            </select></label
          >
          <label
            >服务地址（Base URL）<input
              v-model.trim="draft.base_url"
              required
              type="url"
              maxlength="500"
              pattern="https://.+"
              :readonly="draft.provider !== 'custom'"
              placeholder="https://example.org/v1"
          /></label>
          <label
            >模型名称<input
              v-model.trim="draft.model"
              required
              maxlength="160"
              placeholder="填写服务商提供的模型 ID"
          /></label>
          <p v-if="modal === 'edit'" class="explain">
            保存后需要重新设置密钥并测试连接；修改服务地址后旧密钥不会发送到新地址。
          </p>
        </template>
        <template v-else-if="target">
          <p class="wrap-anywhere">
            {{ target.name }} · {{ target.model }}<br /><b>{{
              host(target.base_url)
            }}</b>
          </p>
          <p v-if="modal === 'test'">
            将发送固定测试文本，可能产生少量费用，不会发送论文或草稿。
          </p>
          <template v-else>
            <label v-if="modal === 'key'"
              >API Key<input
                ref="secretField"
                type="password"
                autocomplete="new-password"
                required
                maxlength="4096"
            /></label>
            <label
              >{{ modal === "key" ? "设置独立解锁口令" : "本机解锁口令"
              }}<input
                ref="phraseField"
                type="password"
                autocomplete="new-password"
                minlength="10"
                required
                placeholder="至少 10 个字符"
            /></label>
            <small
              >忘记口令需要重新输入 API
              Key。关页后已获授权的任务可继续，主动退出会撤销当前会话授权。</small
            >
            <button
              v-if="modal === 'unlock'"
              type="button"
              class="text-teal-800"
              @click="show('key', target)"
            >
              忘记口令，重新设置密钥
            </button>
          </template>
        </template>
        <p role="alert" v-if="notice" class="error">{{ notice }}</p>
        <button class="primary" :disabled="busy">
          {{
            busy
              ? "处理中…"
              : modal === "create"
                ? "保存配置并设置密钥"
                : modal === "edit"
                  ? "保存修改"
                  : modal === "key"
                    ? "加密保存并解锁"
                    : modal === "unlock"
                      ? "解锁"
                      : "确认测试"
          }}
        </button>
      </form>
    </ElDialog>
  </main>
</template>
<style scoped>
.settings-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(270px, 1fr);
  gap: clamp(28px, 5vw, 86px);
  margin-top: 36px;
}
.settings-grid > form {
  align-self: start;
  border-left: 1px solid var(--line);
  padding-left: clamp(22px, 3vw, 54px);
  min-width: 0;
}
h2,
.key-actions,
.key-actions span {
  display: flex;
  align-items: center;
  gap: 9px;
}
h2 {
  font-size: 17px;
  font-weight: 620;
}
h2 svg,
.key-actions button {
  color: var(--pine);
}
.setup {
  background: #f4f8f7;
  padding: 30px;
  border-radius: 10px;
  line-height: 1.9;
  margin-top: 18px;
}
.setup strong {
  color: var(--pine);
  font-size: 16px;
}
.setup p {
  margin-top: 6px;
  max-width: 33em;
}
.explain,
small {
  color: #586e76;
  line-height: 1.7;
  font-size: 13px;
}
.explain {
  margin: 12px 0 18px;
}
article {
  padding: 24px 0;
  border-bottom: 1px solid var(--line);
  overflow-wrap: anywhere;
}
article strong {
  font-size: 16px;
}
article p {
  margin-top: 8px;
}
.key-actions {
  gap: 16px;
  flex-wrap: wrap;
  margin-top: 18px;
  font-size: 13px;
}
.key-actions span {
  margin-right: auto;
}
.key-actions svg {
  width: 14px;
}
details {
  border-block: 1px solid var(--line);
  padding: 16px 0;
}
details label {
  margin-top: 14px;
}
summary {
  cursor: pointer;
  color: var(--pine);
}
@media (max-width: 940px) {
  .settings-grid {
    display: block;
  }
  .settings-grid > form {
    padding: 24px 0;
    border: 0;
    border-top: 1px solid var(--line);
    margin-top: 24px;
  }
}
</style>
