export type Visual = {
  index: number
  kind: string
  box: number[] | null
  page: number | null
  after: boolean
  legacy?: boolean
}

export type Row = {
  visuals?: Visual[]
  preserved?: boolean
  number: number
  page: number | null
  label: string
  section: string
  heading: boolean
  text: string | null
}

export type PageGroup = { page: number; items: Row[] }

// 按解析页码归并段落与图表；跨页图表进入自己的页组，避免同页分组被后续 Map 覆盖。
export function groupPages(
  rows: Row[],
  all: boolean,
  pageCount?: number,
): PageGroup[] {
  const groups = new Map<number, PageGroup>()
  const group = (page: number) => {
    let found = groups.get(page)
    if (!found) {
      found = { page, items: [] }
      groups.set(page, found)
    }
    return found
  }
  let last = rows.find((row) => row.page)?.page ?? 1
  for (const item of rows) {
    const page = item.page ?? last
    last = page
    group(page).items.push({
      ...item,
      visuals: item.visuals?.filter((v) => !v.page || v.page === page) ?? [],
    })
    for (const visual of item.visuals ?? []) {
      if (!visual.page || visual.page === page) continue
      group(visual.page).items.push({
        ...item,
        number: -visual.index - 1,
        page: visual.page,
        text: "",
        visuals: [visual],
      })
    }
  }
  const ordered = [...groups.values()].sort((a, b) => a.page - b.page)
  if (!all || !ordered.length) return ordered
  const total = Math.max(pageCount ?? 0, ...ordered.map((g) => g.page))
  if (total > 2000) return ordered
  return Array.from(
    { length: total },
    (_, i) => groups.get(i + 1) ?? { page: i + 1, items: [] },
  )
}
