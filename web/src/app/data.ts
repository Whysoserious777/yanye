import axios from "axios"
import { defineStore } from "pinia"
import { ElMessage } from "element-plus"
export type User = {
  id: string
  username: string
  nickname?: string
  used_bytes: number
  limit_bytes: number
  max_file_bytes?: number
}
export type Project = { id: string; title: string; goal?: string }
export type Paper = {
  id: string
  title: string
  authors?: string
  year?: number
  doi?: string
  current_version_id?: string
  parse_state?: string
  venue?: string
  size_bytes: number
  project_ids: string[]
  links?: string[]
  abstract?: string
  can_fetch?: boolean
  created_at: string
  updated_at: string
}
export type Version = {
  id: string
  paper_id: string
  version_no: number
  size_bytes: number
  filename: string
  created_at: string
}
export type Metadata = Pick<
  Paper,
  "title" | "authors" | "year" | "doi" | "abstract" | "venue"
>
export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE || "/api/v1",
  timeout: 45000,
})
api.interceptors.request.use((config) => {
  const jwt = sessionStorage.getItem("session")
  if (jwt) config.headers.Authorization = "Bearer " + jwt
  return config
})
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401 && sessionStorage.getItem("session")) {
      sessionStorage.setItem("session", "")
      location.replace("/login")
    }
    return Promise.reject(error)
  },
)
export function errorText(error: unknown) {
  if (axios.isAxiosError(error))
    return error.response?.data?.message || "请求失败，请检查服务状态后重试"
  return error instanceof Error ? error.message : "操作未完成，请重试"
}
export function errorCode(error: unknown) {
  if (axios.isAxiosError(error))
    return String(error.response?.data?.code || "")
  if (error && typeof error === "object" && "code" in error)
    return String((error as { code?: unknown }).code || "")
  return ""
}
export const mb = (size: number) => +(size / 1000000).toFixed(2) + " MB"
export const now = () => new Date().toISOString()
export async function list<T>(url: string) {
  const items: T[] = []
  let cursor: string | null = null
  do {
    const res: { data: { items: T[]; next_cursor: string | null } } =
      await api.get(url, { params: { cursor, limit: 100 } })
    items.push(...res.data.items)
    cursor = res.data.next_cursor
  } while (cursor)
  return items
}
export const useLibrary = defineStore("library", {
  state: () => ({
    demo: false,
    user: null as User | null,
    projects: [] as Project[],
    papers: [] as Paper[],
    versions: [] as Version[],
    files: new Map<string, File>(),
    recent: [] as string[],
    loading: false,
  }),
  actions: {
    async reload() {
      if (this.demo) return
      this.loading = true
      try {
        const [me, papers, projects] = await Promise.all([
          api.get("/me"),
          list<Paper>("/papers"),
          list<Project>("/projects"),
        ])
        this.user = me.data
        this.papers = papers
        this.projects = projects
        this.recent = JSON.parse(
          sessionStorage.getItem("recent-" + me.data.id) || "[]",
        )
      } catch (error) {
        ElMessage.error(errorText(error))
      } finally {
        this.loading = false
      }
    },
    remember(id: string) {
      this.recent = [id, ...this.recent.filter((x) => x !== id)].slice(0, 20)
      if (!this.demo && this.user)
        sessionStorage.setItem(
          "recent-" + this.user.id,
          JSON.stringify(this.recent),
        )
    },
    async deletePaper(paper: Paper) {
      let pending = false
      if (!this.demo) {
        const { data } = await api.delete<{ cleanup_pending: boolean }>(
          "/papers/" + paper.id,
        )
        pending = data.cleanup_pending
      } else {
        if (paper.current_version_id)
          this.files.delete(paper.current_version_id)
        this.versions = this.versions.filter((v) => v.paper_id !== paper.id)
        if (this.user)
          this.user.used_bytes = Math.max(
            0,
            this.user.used_bytes - paper.size_bytes,
          )
      }
      this.papers = this.papers.filter((p) => p.id !== paper.id)
      this.recent = this.recent.filter((id) => id !== paper.id)
      if (!this.demo && this.user) {
        sessionStorage.setItem(
          "recent-" + this.user.id,
          JSON.stringify(this.recent),
        )
        await this.reload()
      }
      return pending
    },
    async save(meta: Metadata, file?: File, paper?: Paper) {
      if (file && paper?.current_version_id) throw new Error("该论文已有全文")
      if (!this.demo) {
        const body = new FormData()
        if (file) body.set("file", file)
        if (file)
          Object.entries(meta).forEach(([k, v]) => {
            if (v) body.set(k, String(v))
          })
        if (!paper)
          return (await api.post<Paper>("/papers", file ? body : meta)).data
        if (file)
          return (
            await api.post<Paper>("/papers/" + paper.id + "/versions", body)
          ).data
        return (
          await api.patch<Paper>("/papers/" + paper.id, {
            ...meta,
            year: meta.year || null,
            doi: meta.doi || null,
          })
        ).data
      }
      // 演示数据仅驻留在当前页面内，不向后台上传。
      const item: Paper = paper || {
        id: crypto.randomUUID(),
        ...meta,
        parse_state: "idle",
        size_bytes: 0,
        project_ids: [],
        created_at: now(),
        updated_at: now(),
      }
      if (file) {
        if (
          this.user &&
          this.user.used_bytes + file.size > this.user.limit_bytes
        )
          throw new Error("演示空间不足")
        const id = crypto.randomUUID()
        this.files.set(id, file)
        item.size_bytes = file.size
        item.current_version_id = id
        Object.assign(item, meta)
        this.versions.unshift({
          id,
          paper_id: item.id,
          version_no: 1,
          size_bytes: file.size,
          filename: file.name,
          created_at: now(),
        })
        if (this.user) this.user.used_bytes += file.size
      } else Object.assign(item, meta)
      if (!paper) this.papers.unshift(item)
      return item
    },
    async link(paper: Paper, id: string) {
      if (!this.demo) await api.put("/projects/" + id + "/papers/" + paper.id)
      else if (!paper.project_ids.includes(id)) paper.project_ids.push(id)
    },
  },
})
