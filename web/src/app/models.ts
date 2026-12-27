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
export const readSettings = async () =>
  (await api.get<Settings>("/models")).data

// 原始密钥只在当前页面内存中存活，不经过 Pinia、缓存或通用错误拦截器。
const memory = new Map<string, string>()
const epoch = ref(0)
const maxIdle = 30 * 60 * 1000
let last = Date.now(),
  timer = 0
export function lockAll() {
  memory.clear()
  epoch.value++
  window.clearTimeout(timer)
}
function expire() {
  if (Date.now() - last >= maxIdle) lockAll()
  else if (memory.size)
    timer = window.setTimeout(expire, maxIdle - (Date.now() - last))
}
function check() {
  if (memory.size && Date.now() - last >= maxIdle) lockAll()
}
for (const event of [
  "pointerdown",
  "pointermove",
  "keydown",
  "wheel",
  "touchstart",
  "input",
]) {
  window.addEventListener(
    event,
    (e) => {
      if (!e.isTrusted) return
      check()
      last = Date.now()
    },
    { passive: true, capture: true },
  )
}
document.addEventListener("visibilitychange", check)
window.addEventListener("focus", check)
window.addEventListener("pagehide", lockAll)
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
export function unlocked(user: string, p: Profile) {
  check()
  return epoch.value >= 0 && memory.has(binding(user, p))
}
type RecordData = {
  salt: Uint8Array<ArrayBuffer>
  iv: Uint8Array<ArrayBuffer>
  cipher: ArrayBuffer
}
function record(id: string, value?: RecordData, remove = false) {
  return new Promise<RecordData | undefined>((resolve, reject) => {
    const fail = () =>
      reject(new Error("无法访问本机密钥，请检查浏览器存储权限"))
    const open = indexedDB.open("yanye-models", 1)
    open.onupgradeneeded = () => open.result.createObjectStore("keys")
    open.onerror = fail
    open.onsuccess = () => {
      const db = open.result
      const tx = db.transaction("keys", value || remove ? "readwrite" : "readonly")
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
  return Boolean(await record(binding(user, p)))
}
export async function forgetKey(user: string, p: Profile) {
  const id = binding(user, p)
  memory.delete(id)
  if (!memory.size) window.clearTimeout(timer)
  epoch.value++
  await record(id, undefined, true)
}
const encoder = new TextEncoder()
export async function openKey(
  user: string,
  p: Profile,
  phrase: string,
  secret?: string,
) {
  if (!crypto.subtle) throw new Error("本机加密需使用 HTTPS 或 localhost")
  const generation = epoch.value
  const keyId = binding(user, p)
  const box = secret
    ? {
        salt: crypto.getRandomValues(new Uint8Array(16)),
        iv: crypto.getRandomValues(new Uint8Array(12)),
        cipher: new ArrayBuffer(0),
      }
    : await record(keyId)
  if (!box) throw new Error("本机尚未设置此密钥")
  const root = await crypto.subtle.importKey(
    "raw",
    encoder.encode(phrase),
    "PBKDF2",
    false,
    ["deriveKey"],
  )
  const key = await crypto.subtle.deriveKey(
    { name: "PBKDF2", salt: box.salt, hash: "SHA-256", iterations: 600000 },
    root,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  )
  const algorithm = {
    name: "AES-GCM",
    iv: box.iv,
    additionalData: encoder.encode(keyId),
  }
  if (secret) {
    if (!/^[!-~]+$/.test(secret))
      throw new Error("请检查 API Key 是否含空格或特殊字符")
    box.cipher = await crypto.subtle.encrypt(
      algorithm,
      key,
      encoder.encode(secret),
    )
    await record(keyId, box)
  } else {
    try {
      secret = new TextDecoder().decode(
        await crypto.subtle.decrypt(algorithm, key, box.cipher),
      )
    } catch {
      throw new Error("本机口令不正确或密钥已失效，请重试或重新设置")
    }
  }
  if (generation !== epoch.value) throw new Error("已锁定，请重新解锁")
  last = Date.now()
  memory.set(keyId, secret)
  epoch.value++
  window.clearTimeout(timer)
  expire()
}

export async function withModel<T>(
  user: string,
  p: Profile,
  path: string,
  payload: unknown,
): Promise<T> {
  check()
  const key = memory.get(binding(user, p))
  if (!key) throw new Error("请先在模型设置中解锁本机密钥")
  const url = new URL(api.getUri({ url: path }), location.origin)
  if (url.origin !== location.origin && url.protocol !== "https:")
    throw new Error("请通过安全连接访问 API")
  let response: Response
  try {
    response = await fetch(url, {
      method: "POST",
      redirect: "error",
      cache: "no-store",
      signal: AbortSignal.timeout(90000),
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + sessionStorage.getItem("session"),
        "X-Model-Key": key,
      },
      body: JSON.stringify(payload),
    })
  } catch {
    throw new Error("未收到有效回复，已发请求可能已计费，请先核对用量")
  }
  if (response.status === 401) {
    lockAll()
    sessionStorage.setItem("session", "")
    location.replace("/login")
    throw new Error("请重新登录")
  }
  const body = await response.json().catch(() => null)
  if (!response.ok || !body)
    throw new Error(body?.message || "调用未完成，请检查服务商和模型设置")
  return body
}
