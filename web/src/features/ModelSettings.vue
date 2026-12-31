<script setup lang="ts">
import ParsePreference from "./ParsePreference.vue"
import { computed, onMounted, onBeforeUnmount, ref } from "vue"
import { ElDialog, ElMessage } from "element-plus"
import {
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
  requestModel,
  saveKey,
  readSettings,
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
  resetEndpoint()
  draft.value.base_url = vendors[draft.value.provider][1]
}
const state = ref(defaults()),
  ready = ref(false),
  busy = ref(false),
  notice = ref(""),
  storageWarning = ref("")
const saved = ref<string[]>([])
const pendingCleanup = ref<Profile[]>([])
async function cleanupKey(p: Profile) {
  try {
    await forgetKey(user, p)
    pendingCleanup.value = pendingCleanup.value.filter(
      (old) => old.id !== p.id || old.revision !== p.revision,
    )
  } catch {
    if (
      !pendingCleanup.value.some(
        (old) => old.id === p.id && old.revision === p.revision,
      )
    )
      pendingCleanup.value.push(p)
  }
}
const available = computed(() => state.value.items.filter((p) => p.tested))
const modal = ref<"" | "create" | "edit" | "key" | "test">(""),
  target = ref<Profile>()
const titles = {
  create: "新建配置",
  edit: "编辑配置",
  key: "连接已有模型",
  test: "测试连接",
}
const secretField = ref<HTMLInputElement>()
const catalog = ref<string[]>([])
const manual = ref(false)
const connected = ref(false)
const enteredKey = ref(false)
const nameOnly = computed(
  () =>
    modal.value === "edit" &&
    !enteredKey.value &&
    draft.value.provider === target.value?.provider &&
    draft.value.base_url === target.value?.base_url,
)
function keyChanged() {
  enteredKey.value = !!secretField.value?.value.trim()
  invalidate()
}
function invalidate() {
  notice.value = ""
  connected.value = false
  catalog.value = []
  manual.value = false
  draft.value.model = ""
}
function resetEndpoint() {
  invalidate()
  clearFields()
}
function clearFields() {
  enteredKey.value = false
  if (secretField.value) secretField.value.value = ""
}
function show(action: typeof modal.value, p?: Profile) {
  resetEndpoint()
  target.value = p
  notice.value = ""
  if (action === "create") draft.value = fresh()
  else if ((action === "edit" || action === "key") && p)
    draft.value = {
      name: p.name,
      provider: p.provider as keyof typeof vendors,
      base_url: p.base_url,
      model: "",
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
      state.value = await readSettings(user)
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
function needsKey(p: Profile) {
  return !db.demo && !saved.value.includes(p.id)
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
    await cleanupKey(p)
    ElMessage.success("模型配置已删除")
  })
}
function act() {
  run(async () => {
    const p = target.value
    if (modal.value === "test" && p) {
      const result = await withModel<Profile>(
        user,
        p,
        "/models/" + p.id + "/test",
        { revision: p.revision },
      )
      state.value.items = state.value.items.map((x) =>
        x.id === p.id ? result : x,
      )
      ElMessage.success({ message: "测试已通过", duration: 2500 })
      show("")
      return
    }
    if (nameOnly.value && p) {
      if (!draft.value.name || draft.value.name === p.name) return
      const { data } = await api.patch<Profile>("/models/" + p.id + "/name", {
        name: draft.value.name,
        previous_name: p.name,
        revision: p.revision,
      })
      state.value.items = state.value.items.map((x) =>
        x.id === p.id ? data : x,
      )
      show("")
      ElMessage.success("配置名称已更新")
      return
    }
    const secret = secretField.value!.value.trim()
    const { provider, base_url, model, name } = draft.value
    if (!connected.value) {
      const result = await requestModel<{ models: string[]; manual?: boolean }>(
        secret,
        "/models/discover",
        { provider, base_url },
      )
      if (!result.models.length && !result.manual)
        throw new Error("连接成功，但没有返回可用模型，请检查账号权限。")
      catalog.value = result.models
      manual.value = !!result.manual
      connected.value = true
      draft.value.model =
        p && (manual.value || catalog.value.includes(p.model)) ? p.model : ""
      return
    }
    if (!model || (!manual.value && !catalog.value.includes(model)))
      throw new Error("请选择模型")
    const payload = {
      provider,
      base_url,
      model,
      name: name || model.slice(0, 80),
    }
    let result: Profile
    if (modal.value === "key" && p) {
      result = await requestModel<Profile>(
        secret,
        "/models/" + p.id + "/test",
        { revision: p.revision },
      )
    } else if (p) {
      result = await requestModel<Profile>(
        secret,
        "/models/" + p.id,
        { ...payload, revision: p.revision },
        "PATCH",
      )
    } else {
      result = await requestModel<Profile>(secret, "/models", payload)
    }
    if (p)
      state.value.items = state.value.items.map((x) =>
        x.id === p.id ? result : x,
      )
    else state.value.items.push(result)
    show("")
    if (p && p.revision !== result.revision) {
      saved.value = saved.value.filter((id) => id !== p.id)
      await cleanupKey(p)
    }
    try {
      await saveKey(user, result, secret)
      if (!saved.value.includes(result.id)) saved.value.push(result.id)
      ElMessage.success({ message: "测试已通过，配置已保存", duration: 2500 })
    } catch {
      throw new Error(
        "模型配置已保存，但 API Key 保存失败。请检查浏览器存储权限，再重新连接。",
      )
    }
  })
}
</script>
<template>
  <main class="preferences">
    <section class="heading">
      <h1>模型设置</h1>
      <ParsePreference v-if="!db.demo" />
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
    <p
      v-for="old in pendingCleanup"
      :key="old.id + ':' + old.revision"
      role="alert"
      class="error"
    >
      “{{ old.name }}”的配置变更已保存，但此浏览器中的旧密钥清理失败。
      <button :disabled="busy" @click="run(() => cleanupKey(old))">
        重试清理
      </button>
    </p>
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
            填写服务地址和 API
            Key，点击连接后选择模型。验证通过后，可在调用偏好中设置主模型。
          </p>
        </div>
        <article v-for="p of state.items" :key="p.id">
          <div class="profile-info">
            <div class="heading">
              <strong>{{ p.name }}</strong>
              <span v-if="!p.tested" class="status missing">待测试</span>
              <span v-else-if="needsKey(p)" class="status missing">
                需重新填写 API Key
              </span>
              <span v-else-if="inUse(p)" class="status">使用中</span>
            </div>
            <p>{{ p.model }}</p>
          </div>
          <div class="key-actions">
            <button :disabled="busy || db.demo" @click="show('key', p)">
              {{ saved.includes(p.id) ? "更换 API Key" : "填写 API Key" }}
            </button>
            <button
              :disabled="busy || !saved.includes(p.id)"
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
          API Key
          加密保存在当前浏览器，刷新后自动使用。请在可信设备上操作。更换浏览器或升级旧口令配置时，需重新填写一次
          API Key。
        </p>
      </section>
      <form class="fields" @submit.prevent="commit">
        <h2><Settings2 />调用偏好</h2>
        <label
          >主模型
          <select v-model="state.main_profile_id">
            <option :value="null">暂不指定</option>
            <option v-for="p of available" :key="p.id" :value="p.id">
              {{ p.name }} · {{ p.model }}{{ needsKey(p) ? "（需重新填写 API Key）" : "" }}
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
                {{ p.name }}{{ needsKey(p) ? "（需重新填写 API Key）" : "" }}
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
      :width="modal === 'edit' ? 'min(640px,94vw)' : 'min(480px,94vw)'"
      align-center
      :close-on-click-modal="false"
      :show-close="!busy"
      :close-on-press-escape="!busy"
      destroy-on-close
      @close="show('')"
    >
      <form
        v-if="modal"
        class="fields"
        :class="{ 'edit-grid': modal === 'edit' }"
        autocomplete="off"
        @submit.prevent="act"
      >
        <template v-if="modal !== 'test'">
          <label v-if="modal === 'edit'"
            >配置名称<input
              v-model.trim="draft.name"
              maxlength="80"
              required
              :disabled="busy"
          /></label>
          <label
            >服务商<select
              v-model="draft.provider"
              :disabled="busy || modal === 'key'"
              @change="providerChanged"
            >
              <option v-for="(vendor, id) in vendors" :key="id" :value="id">
                {{ vendor[0] }}
              </option>
            </select></label
          >
          <label
            >服务地址（Base URL）<input
              v-model.trim="draft.base_url"
              @input="resetEndpoint"
              :disabled="busy || modal === 'key'"
              required
              type="url"
              maxlength="500"
              pattern="https://.+"
              :readonly="
                draft.provider !== 'custom' && draft.provider !== 'qwen'
              "
              placeholder="https://example.org/v1"
          /></label>
          <p v-if="draft.provider === 'qwen'" class="explain">
            可填写百炼控制台提供的地域或工作空间地址，保留 /compatible-mode/v1。
          </p>
          <p v-if="draft.provider === 'custom'" class="explain">
            仅支持 OpenAI Chat Completions
            兼容服务。该地址将收到密钥和请求内容，请核实域名。无需填写
            /chat/completions。
          </p>
          <label
            >API Key<input
              type="password"
              ref="secretField"
              autocomplete="new-password"
              :required="!nameOnly"
              maxlength="4096"
              :disabled="busy"
              @input="keyChanged"
              :placeholder="
                modal === 'edit' ? '仅改名称时留空' : '填写服务商提供的 API Key'
              "
          /></label>
          <template v-if="connected">
            <small v-if="manual"
              >未找到模型列表接口，尚未验证 API Key。请核对地址，或手动填写模型
              ID 后验证。</small
            >
            <small v-else
              >连接成功，返回
              {{ catalog.length }} 个模型。保存时将验证对话权限。</small
            >
            <template v-if="modal === 'key'">
              <p class="wrap-anywhere">当前模型 · {{ target?.model }}</p>
              <p v-if="!draft.model" class="error">
                此密钥的列表中没有当前模型，请检查权限或新建配置。
              </p>
            </template>
            <template v-else>
              <label v-if="manual"
                >模型 ID<input
                  v-model.trim="draft.model"
                  maxlength="160"
                  required
                  :disabled="busy"
              /></label>
              <label v-else
                >选择模型<select
                  v-model="draft.model"
                  required
                  :disabled="busy"
                >
                  <option value="" disabled>请选择对话模型</option>
                  <option v-for="id in catalog" :key="id" :value="id">
                    {{ id }}
                  </option>
                </select></label
              >
              <label v-if="modal === 'create'"
                >配置名称（可选）<input
                  v-model.trim="draft.name"
                  maxlength="80"
                  :disabled="busy"
                  :placeholder="draft.model || '默认使用模型名称'"
              /></label>
            </template>
          </template>
        </template>
        <p v-else-if="target" class="wrap-anywhere">
          {{ target.model }} · {{ host(target.base_url) }}
        </p>
        <small v-if="connected || modal === 'test'"
          >将发送一条测试消息，可能产生少量费用。不会发送论文或草稿。</small
        >
        <p role="alert" v-if="notice" class="error">{{ notice }}</p>
        <button
          v-if="nameOnly"
          class="primary"
          :disabled="busy || !draft.name || draft.name === target?.name"
        >
          保存名称
        </button>
        <button
          v-else
          class="primary"
          :disabled="busy || (connected && !draft.model)"
        >
          {{
            busy
              ? "处理中…"
              : modal === "test"
                ? "确认测试"
                : connected
                  ? "验证并保存"
                  : "连接"
          }}
        </button>
      </form>
    </ElDialog>
  </main>
</template>
<style scoped>
.edit-grid {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 16px;
}
.edit-grid > :is(p, small, button, label:nth-of-type(5)) {
  grid-column: 1 / -1;
  margin: 0;
}
.edit-grid > .explain {
  grid-row: 3;
}
.edit-grid > label {
  align-content: start;
}
.edit-grid :is(input, select) {
  height: 40px;
}
@media (max-width: 600px) {
  .edit-grid > .explain {
    grid-row: auto;
  }
  .edit-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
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
.key-actions {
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
article:first-of-type {
  margin-top: 12px;
}
article {
  display: flex;
  align-items: flex-end;
  flex-wrap: wrap;
  gap: 8px 16px;
  padding: 12px 0;
  border-bottom: 1px solid var(--line);
  overflow-wrap: anywhere;
}
.profile-info {
  flex: 1 1 160px;
  min-width: 0;
}
.profile-info .heading {
  justify-content: flex-start;
  gap: 4px 10px;
}
article strong {
  font-size: 16px;
}
article p {
  margin-top: 2px;
}
.key-actions {
  gap: 16px;
  flex-wrap: wrap;
  margin-left: auto;
  font-size: 13px;
}
.key-actions button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 32px;
  white-space: nowrap;
}
.key-actions {
  justify-content: flex-end;
}
@media (max-width: 480px) {
  .key-actions {
    width: 100%;
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 6px 12px;
  }
}
.key-actions svg {
  width: 14px;
  height: 14px;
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
