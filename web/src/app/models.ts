import { ref } from "vue"
import { api, type Paper } from "./data"

export type Profile = {
  id: string
  name: string
  provider: string
  base_url: string
  model: string
  revision: number
  tested: boolean
}
export interface Settings {
  items: Profile[]
  main_profile_id: string | null
  bindings: Record<string, string>
  fee_mode: "default" | "custom" | "off"
  threshold: number
}
export function defaults(): Settings {
  return {
    items: [],
    main_profile_id: null,
    bindings: {},
    fee_mode: "default",
    threshold: 50000,
  }
}
export type Saved = { paper: Paper; download_status: string; message: string }
export function publicLink(url?: string | null) {
  if (!url) return ""
  try {
    const u = new URL(url)
    if (["https:", "http:"].includes(u.protocol) && !u.password && !u.username)
      return u.href
  } catch {
    return ""
  }
  return ""
}
export function host(url: string) {
  return publicLink(url) ? new URL(url).host : ""
}
const available = ref(new Set<string>())
export function lockAll() {
  available.value.clear()
}
export async function readSettings(user: string) {
  const settings = (await api.get<Settings>("/models")).data
  await Promise.all(
    settings.items.map(async (p) => {
      const id = binding(user, p)
      if (await configured(user, p).catch(() => false)) available.value.add(id)
      else available.value.delete(id)
    }),
  )
  return settings
}
function binding(user: string, p: Profile) {
  return JSON.stringify([
    location.origin,
    user,
    p.id,
    p.revision,
    p.base_url,
    p.model,
  ])
}
export function hasKey(user: string, p: Profile) {
  return available.value.has(binding(user, p))
}
type RecordData = {
  key: CryptoKey
  iv: Uint8Array<ArrayBuffer>
  cipher: ArrayBuffer
}
function record(id: string, value?: RecordData, remove = false) {
  return new Promise<RecordData | undefined>((resolve, reject) => {
    const fail = () =>
      reject(new Error("无法访问 API Key，请检查浏览器存储权限"))
    const open = indexedDB.open("yanye-models", 1)
    open.onupgradeneeded = () => open.result.createObjectStore("keys")
    open.onerror = fail
    open.onsuccess = () => {
      const db = open.result
      const tx = db.transaction(
        "keys",
        value || remove ? "readwrite" : "readonly",
      )
      const store = tx.objectStore("keys")
      const req = remove
        ? store.delete(id)
        : value
          ? store.put(value, id)
          : store.get(id)
      tx.oncomplete = () => resolve(remove ? undefined : value || req.result)
      tx.onabort = fail
      db.close()
    }
  })
}
export async function configured(user: string, p: Profile) {
  return Boolean((await record(binding(user, p)))?.key)
}
export async function forgetKey(user: string, p: Profile) {
  const id = binding(user, p)
  available.value.delete(id)
  await record(id, undefined, true)
}
const encoder = new TextEncoder()
export async function saveKey(user: string, p: Profile, secret: string) {
  const id = binding(user, p)
  const key = await crypto.subtle.generateKey(
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  )
  const iv = crypto.getRandomValues(new Uint8Array(12))
  const cipher = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv, additionalData: encoder.encode(id) },
    key,
    encoder.encode(secret),
  )
  await record(id, { key, iv, cipher })
  available.value.add(id)
}

type Stream = { signal: AbortSignal; partial: (text: string) => void }
export async function withModel<T>(
  user: string,
  p: Profile,
  path: string,
  payload: unknown,
  timeoutMs = 90000,
  version?: number,
  stream?: Stream,
): Promise<T> {
  const id = binding(user, p)
  const session = sessionStorage.getItem("session")
  const box = await record(id)
  if (!box?.key) throw new Error("请先在模型设置中填写 API Key")
  let key: string
  try {
    key = new TextDecoder().decode(
      await crypto.subtle.decrypt(
        { name: "AES-GCM", iv: box.iv, additionalData: encoder.encode(id) },
        box.key,
        box.cipher,
      ),
    )
  } catch {
    throw new Error("无法读取 API Key，请重新填写")
  }
  if (!session || session !== sessionStorage.getItem("session"))
    throw new Error("登录状态已变化，请重试")
  return requestModel<T>(key, path, payload, "POST", timeoutMs, version, stream)
}

export async function requestModel<T>(
  key: string,
  path: string,
  payload: unknown,
  method = "POST",
  timeoutMs = 90000,
  version?: number,
  stream?: Stream,
): Promise<T> {
  if (!crypto.subtle) throw new Error("请通过 HTTPS 或 localhost 访问")
  if (!/^[!-~]+$/.test(key) || key.length > 4096)
    throw new Error("请检查 API Key 是否为空或包含空格、特殊字符")
  const url = new URL(api.getUri({ url: path }), location.origin)
  if (url.origin !== location.origin && url.protocol !== "https:")
    throw new Error("请通过安全连接访问 API")
  let response: Response
  try {
    response = await fetch(url, {
      method,
      redirect: "error",
      cache: "no-store",
      signal: stream
        ? AbortSignal.any([stream.signal, AbortSignal.timeout(timeoutMs)])
        : AbortSignal.timeout(timeoutMs),
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + sessionStorage.getItem("session"),
        "X-Model-Key": key,
        ...(stream ? { Accept: "application/x-ndjson" } : {}),
        ...(version === undefined ? {} : { "If-Match": String(version) }),
      },
      body: JSON.stringify(payload),
    })
  } catch {
    if (path === "/models/discover")
      throw new Error("连接失败，请检查网络和服务地址")
    throw new Error("未收到有效回复，已发请求可能已计费，请先核对用量")
  }
  if (response.status === 401) {
    lockAll()
    sessionStorage.setItem("session", "")
    location.replace("/login")
    throw new Error("请重新登录")
  }
  if (
    stream &&
    response.ok &&
    response.body &&
    response.headers.get("content-type")?.includes("application/x-ndjson")
  ) {
    const reader = response.body
      .pipeThrough(new TextDecoderStream())
      .getReader()
    let buffer = ""
    while (true) {
      const { done, value } = await reader.read()
      if (done) throw new Error("回复中断，请检查历史对话与模型用量")
      buffer += value
      const lines = buffer.split("\n")
      buffer = lines.pop()!
      for (const line of lines) {
        const event = JSON.parse(line)
        if (event.error) throw new Error(event.error)
        if (event.result) return event.result
        if (event.partial) stream.partial(event.partial)
      }
    }
  }
  const body = await response.json().catch(() => null)
  if (!response.ok || !body) {
    const error = new Error(
      body?.message || "调用未完成，请检查服务商和模型设置",
    ) as Error & { code?: string }
    // 保留业务错误码，供调用方区分费用/解析授权确认与普通失败。
    if (body?.code) error.code = String(body.code)
    throw error
  }
  return body
}
