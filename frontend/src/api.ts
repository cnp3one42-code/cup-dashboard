// Typed client for the CUP dashboard API. basePath is read once from /api/health
// (it varies by environment: /cup-dashboard on the deployed server).
export type Health = {
  status: string
  app: string
  version: string
  basePath: string
  db: string
}

export type Unit = { hospcode: string; name: string }

export type Meta = {
  appName: string
  version: string
  basePath: string
  bYears: string[]
  defaultYear: string
  units: Unit[]
}

export type AuthMe = {
  authEnabled: boolean
  user: { username: string; role: string } | null
}

export type CatalogReport = {
  reportKey?: string
  reportId?: string
  catId?: string
  nameTh?: string
  table?: string
  [k: string]: unknown
}
export type CatalogSub = { sub?: string; reports?: CatalogReport[] }
export type CatalogMain = { main?: string; subs?: CatalogSub[] }
export type Catalog = { menu?: CatalogMain[] }

export type KpiDef = {
  id: string
  label: string
  unit: string
  decimals: number
  direction: 'higher_better' | 'lower_better' | 'neutral'
  target: number | null
  expr: string
}

export type KpiValue = {
  id: string
  label: string
  unit: string
  direction: 'higher_better' | 'lower_better' | 'neutral'
  decimals: number
  target: number | null
  raw: number | null
  value: number | null
  hasData: boolean
  smallSample: boolean
  gap: number | null
  delta?: number | null
}

export type PeriodTotals = Record<string, { n: number; d: number }>

export type QueryResult = {
  reportKey: string
  reportName: string
  year: string
  rollup: string
  primaryKpi: string
  periods: string[]
  scope: { units: number; hasData: number; noData: number }
  kpis: KpiDef[]
  units: { total: number; selected: string[]; names: Record<string, string> }
  overall: {
    numerator: number
    denominator: number
    kpis: Record<string, KpiValue>
    periods: PeriodTotals
    periodKpis: Record<string, Record<string, KpiValue>>
  }
  selection: {
    numerator: number
    denominator: number
    kpis: Record<string, KpiValue>
    periods: PeriodTotals
    periodKpis: Record<string, Record<string, KpiValue>>
  }
  byUnit: Array<{
    hospcode: string
    name: string
    numerator: number
    denominator: number
    hasData: boolean
    kpis: Record<string, KpiValue>
    periods: Record<string, { n: number; d: number }>
  }>
}

let _basePath = ''

export function basePath(): string {
  return _basePath
}

async function json<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init)
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try {
      const body = (await res.json()) as { error?: { message?: string }; detail?: string }
      detail = body?.error?.message ?? body?.detail ?? detail
    } catch {
      /* keep default */
    }
    throw new Error(detail)
  }
  return (await res.json()) as T
}

async function ensureBase(): Promise<void> {
  if (_basePath) return
  const probe = `${import.meta.env.BASE_URL}api/health`
  try {
    const health = await json<Health>(probe)
    _basePath = health.basePath || ''
  } catch {
    _basePath = import.meta.env.BASE_URL.replace(/\/$/, '')
  }
}

function api(url: string): string {
  return `${_basePath}${url}`
}

export async function getMe(): Promise<AuthMe> {
  await ensureBase()
  return json<AuthMe>(api('/api/auth/me'))
}

export async function postLogin(username: string, password: string): Promise<AuthMe> {
  await ensureBase()
  return json<AuthMe>(api('/api/auth/login'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
}

export async function postLogout(): Promise<void> {
  await ensureBase()
  await json<{ ok: boolean }>(api('/api/auth/logout'), { method: 'POST' })
}

export async function getHealth(): Promise<Health> {
  await ensureBase()
  return json<Health>(`${api('')}/api/health`)
}

export async function getMeta(): Promise<Meta> {
  await ensureBase()
  return json<Meta>(api('/api/meta'))
}

export type SchemaList = {
  reports: Array<{ reportKey: string; table: string; ok: boolean; tableExists: boolean | null }>
}

export type OverviewReport = {
  reportKey: string
  name: string
  category: string
  sub: string
  primaryKpi: string
  label: string
  unit: string
  value: number | null
  raw: number | null
  target: number | null
}

export type OverviewCategory = {
  name: string
  reportCount: number
  overall: number | null
}

export type OverviewResult = {
  year: string | null
  count: number
  overall: number | null
  categories: OverviewCategory[]
  reports: OverviewReport[]
}

export async function getOverview(year?: string | null, units?: string[] | null): Promise<OverviewResult> {
  await ensureBase()
  const q = new URLSearchParams()
  if (year) q.set('year', String(year))
  // units = null หมายถึงทุกหน่วย (ไม่ส่งพารามิเตอร์); [] หมายถึงไม่เลือกหน่วยเลย (pooled=0)
  if (units !== null && units !== undefined) q.set('units', units.join(','))
  const qs = q.toString()
  return json<OverviewResult>(`${api('/api/overview')}${qs ? `?${qs}` : ''}`)
}

export async function getSchemas(): Promise<SchemaList> {
  await ensureBase()
  return json<SchemaList>(api('/api/schemas'))
}

export async function getCatalog(): Promise<Catalog> {
  await ensureBase()
  return json<Catalog>(api('/api/catalog'))
}

export type RawResult = {
  reportKey: string
  reportName: string
  table: string
  year: string
  filteredUnits: string[]
  total: number
  page: number
  pageSize: number
  pages: number
  columns: string[]
  rows: Record<string, unknown>[]
  meta: { lastRefreshed: string | null }
}

export async function getRaw(
  key: string,
  params: { year?: string | number | null; units?: string[] | null; page?: number; pageSize?: number },
): Promise<RawResult> {
  await ensureBase()
  const q = new URLSearchParams()
  if (params.year) q.set('year', String(params.year))
  if (params.units && params.units.length) q.set('units', params.units.join(','))
  q.set('page', String(params.page ?? 1))
  q.set('page_size', String(params.pageSize ?? 50))
  return json<RawResult>(`${api('/api/raw/')}${encodeURIComponent(key)}?${q.toString()}`)
}

export async function postQuery(body: {
  key: string
  year?: string | number | null
  units?: string[] | null
  periods?: string[] | null
  rollup?: string
}): Promise<QueryResult> {
  await ensureBase()
  return json<QueryResult>(api('/api/query'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}