import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import OverviewChart from './OverviewChart'
import OverviewGauge from './OverviewGauge'
import TrendChart from './TrendChart'
import GaugeDrill, { UNIT_LABEL, aggregateReports, nodeAggregate, type Bucket, type GaugeNode } from './GaugeDrill'
import { getCatalog, getHealth, getMe, getMeta, getOverview, getRaw, getSchemas, postLogin, postLogout, postQuery, type AuthMe, type Catalog, type CatalogReport, type KpiValue, type Meta, type OverviewReport, type OverviewResult, type QueryResult, type RawResult } from './api'

// สร้างต้นไม้เกจ์ หมวดใหญ่ → หมวดย่อย จาก catalog + ค่ารายงาน (กรองปี+หน่วยแล้ว)
function buildGaugeTree(catalog: Catalog, reports: OverviewReport[], selected: Set<string>): GaugeNode[] {
  const keysOf = (sub: { reports?: CatalogReport[] }) =>
    (sub.reports ?? []).map((r) => r.reportKey).filter((k): k is string => typeof k === 'string' && k.length > 0)

  return (catalog.menu ?? []).map((main) => {
    const mainName = main.main ?? ''
    const subs: GaugeNode[] = (main.subs ?? []).map((sub) => {
      const subName = sub.sub ?? ''
      const avail = reports.filter((r) => r.category === mainName && r.sub === subName)
      const keys = keysOf(sub)
      return {
        key: `${mainName}::${subName}`,
        name: subName,
        agg: nodeAggregate(avail, selected, keys.filter((k) => selected.has(k)).length),
        children: [],
      }
    })
    const mainAvail = reports.filter((r) => r.category === mainName)
    const mainKeys = (main.subs ?? []).flatMap((sub) => keysOf(sub))
    return {
      key: mainName,
      name: mainName,
      agg: nodeAggregate(mainAvail, selected, mainKeys.filter((k) => selected.has(k)).length),
      children: subs,
    }
  })
}

const YEAR_OPTIONS = ['2569', '2570']
const DEFAULT_YEAR_HINT = '2570 = ปีงบประมาณที่ยังไม่ครบ'

// รายละเอียดขั้นลึก (ตารางรายหน่วย, กราฟแนวโน้ม, ข้อมูลดิบ) ยังไม่เปิดใช้งาน — เปิดได้เมื่อต้องการ
const ENABLE_DETAILS = false

// ---------------------------------------------------------------- icons
const MAIN_ICONS: Record<string, string> = {
  'การเข้าถึงบริการ': '🏥',
  'ข้อมูลตอบสนอง Service Plan': '📋',
  'ข้อมูลทั่วไป': '📊',
  'ส่งเสริมป้องกัน': '🛡️',
  'สถานะสุขภาพ': '❤️',
}

const SUB_ICONS: Array<[RegExp, string]> = [
  [/มะเร็ง/i, '🎗️'],
  [/หัวใจ|cardio/i, '❤️'],
  [/ไต/i, '🫘'],
  [/ปอด|copd/i, '🫁'],
  [/จิต|ซึมเศร้า|สมอง/i, '🧠'],
  [/แม่|เด็ก|ทารก/i, '👶'],
  [/ฟัน|ทันต|ช่องปาก/i, '🦷'],
  [/ตา/i, '👁️'],
  [/ยา|เภสัช/i, '💊'],
  [/วัณโรค|ติดต่อ/i, '🦠'],
  [/ประชากร|ชุมชน/i, '👥'],
  [/โภชนา/i, '🥗'],
  [/ภูมิคุ้มกัน|vaccine|epi/i, '💉'],
]

function iconForMain(name: string): string {
  return MAIN_ICONS[name] ?? '📄'
}

function iconForSub(name: string): string {
  for (const [re, icon] of SUB_ICONS) if (re.test(name)) return icon
  return '📁'
}

// ---------------------------------------------------------------- tri-state model
type Tri = 'all' | 'some' | 'none'

function triState(keys: string[], selected: Set<string>): Tri {
  if (keys.length === 0) return 'none'
  let hit = 0
  for (const key of keys) if (selected.has(key)) hit++
  return hit === 0 ? 'none' : hit === keys.length ? 'all' : 'some'
}

function TriCheckbox({
  state,
  disabled,
  onChange,
  label,
}: {
  state: Tri
  disabled?: boolean
  onChange: () => void
  label: string
}) {
  const ref = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = state === 'some'
  }, [state])
  return (
    <input
      ref={ref}
      type="checkbox"
      className="tri-check"
      checked={state === 'all'}
      disabled={disabled}
      onChange={onChange}
      // คลิก checkbox ต้องไม่ทำให้การ์ดสลับสถานะเปิด/ปิด
      onClick={(e) => e.stopPropagation()}
      aria-label={label}
    />
  )
}

// ---------------------------------------------------------------- selection model
type ReportRow = CatalogReport & { reportKey: string }

type SubInfo = {
  key: string
  name: string
  reports: ReportRow[]
  total: number
  allKeys: string[]
  usableCount: number
  selectedCount: number
  state: Tri
}

type MainInfo = {
  name: string
  subs: SubInfo[]
  total: number
  allKeys: string[]
  usableCount: number
  selectedCount: number
  state: Tri
}

export default function App() {
  const [auth, setAuth] = useState<AuthMe | null>(null)
  const [health, setHealth] = useState<{ basePath: string; version: string } | null>(null)
  const [meta, setMeta] = useState<Meta | null>(null)
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [schemaKeys, setSchemaKeys] = useState<Set<string>>(new Set())
  const [noDataKeys, setNoDataKeys] = useState<Set<string>>(new Set())
  const [queryError, setQueryError] = useState<string | null>(null)
  const [overview, setOverview] = useState<OverviewResult | null>(null)
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const [error, setError] = useState<string | null>(null)

  // การเลือก (ความจริงมีที่เดียว: Set<reportKey>) — checkbox ทุกชั้นคำนวณจากชุดนี้
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [activeKey, setActiveKey] = useState<string | null>(null)
  const [selectedUnits, setSelectedUnits] = useState<Set<string>>(new Set())
  const [year, setYear] = useState<string>('2569')
  const [result, setResult] = useState<QueryResult | null>(null)
  const [loading, setLoading] = useState(false)

  // สถานะเปิด (active) ของหมวดหมู่หลัก/ย่อย เพื่อนำทาง — แยกจาก checkbox ที่เป็นการเลือก
  const [activeMains, setActiveMains] = useState<Set<string>>(new Set())
  const [activeSubs, setActiveSubs] = useState<Set<string>>(new Set())
  const [search, setSearch] = useState('')
  const [unitsOpen, setUnitsOpen] = useState(false)

  // -------- auth gate
  const [loginError, setLoginError] = useState<string | null>(null)
  const [loginBusy, setLoginBusy] = useState(false)

  const loadAppData = useCallback(async () => {
    try {
      const [m, c, s] = await Promise.all([getMeta(), getCatalog(), getSchemas()])
      const keys = new Set(s.reports.map((r) => r.reportKey))
      setSchemaKeys(keys)
      setNoDataKeys(new Set(s.reports.filter((r) => r.tableExists === false).map((r) => r.reportKey)))
      setMeta(m)
      setCatalog(c)
      setYear(YEAR_OPTIONS.includes(m.defaultYear) ? m.defaultYear : YEAR_OPTIONS[0])
      setSelectedUnits(new Set(m.units.map((u) => u.hospcode)))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }, [])

  const handleLogin = useCallback(async (username: string, password: string) => {
    setLoginBusy(true)
    setLoginError(null)
    try {
      const me = await postLogin(username, password)
      setAuth(me)
      if (me.authEnabled && me.user) await loadAppData()
    } catch (e) {
      setLoginError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoginBusy(false)
    }
  }, [loadAppData])

  const handleLogout = useCallback(async () => {
    await postLogout().catch(() => undefined)
    setAuth({ authEnabled: true, user: null })
    setMeta(null)
    setCatalog(null)
    setResult(null)
    setOverview(null)
    setSelected(new Set())
    setActiveKey(null)
  }, [])

  const allUnitCodes = useMemo(() => (meta?.units ?? []).map((u) => u.hospcode), [meta])

  // -------- load health / auth / meta / catalog
  useEffect(() => {
    getHealth()
      .then((h) => setHealth({ basePath: h.basePath, version: h.version }))
      .catch((e: Error) => setError(e.message))
    getMe()
      .then((me) => {
        setAuth(me)
        if (!me.authEnabled || me.user) loadAppData()
      })
      .catch((e: Error) => setError(e.message))
  }, [loadAppData])

  // -------- catalog → 3-level model (ทั้ง 3 ชั้น derive จาก selected + schemaKeys)
  const mains = useMemo<MainInfo[]>(() => {
    return (catalog?.menu ?? []).map((main) => {
      const subs: SubInfo[] = (main.subs ?? []).map((sub) => {
        const reports = (sub.reports ?? []).filter(
          (r): r is ReportRow => typeof r.reportKey === 'string' && r.reportKey.length > 0,
        )
        const allKeys = reports.map((r) => r.reportKey)
        return {
          key: `${main.main ?? ''}::${sub.sub ?? ''}`,
          name: sub.sub ?? '',
          reports,
          total: reports.length,
          allKeys,
          usableCount: reports.filter((r) => schemaKeys.has(r.reportKey)).length,
          selectedCount: allKeys.filter((k) => selected.has(k)).length,
          state: triState(allKeys, selected),
        }
      })
      const allKeys = subs.flatMap((s) => s.allKeys)
      return {
        name: main.main ?? '',
        subs,
        total: subs.reduce((a, s) => a + s.total, 0),
        allKeys,
        usableCount: subs.reduce((a, s) => a + s.usableCount, 0),
        selectedCount: allKeys.filter((k) => selected.has(k)).length,
        state: triState(allKeys, selected),
      }
    })
  }, [catalog, schemaKeys, selected])

  const reportIndex = useMemo(() => {
    const index = new Map<string, { name: string; table: string }>()
    for (const main of catalog?.menu ?? []) {
      for (const sub of main.subs ?? []) {
        for (const rep of sub.reports ?? []) {
          const key = rep.reportKey
          if (typeof key === 'string' && key) index.set(key, { name: rep.nameTh ?? key, table: rep.table ?? '' })
        }
      }
    }
    return index
  }, [catalog])

  const allSelectableKeys = useMemo(() => mains.flatMap((m) => m.allKeys), [mains])
  const totalCatalogReports = useMemo(() => mains.reduce((a, m) => a + m.total, 0), [mains])

  const checkedMains = useMemo(() => mains.filter((m) => m.state !== 'none'), [mains])

  // หมวดที่แสดงในขั้นที่ 2 = ถูกเปิด (active) หรือมีรายงานถูกเลือกอยู่
  const openMains = useMemo(
    () => mains.filter((m) => activeMains.has(m.name) || m.selectedCount > 0),
    [mains, activeMains],
  )
  // หมวดย่อยที่แสดงในขั้นที่ 3 = ถูกเปิด หรือมีรายงานถูกเลือกอยู่
  const openSubList = useMemo(
    () =>
      openMains.flatMap((main) =>
        main.subs
          .filter((sub) => activeSubs.has(sub.key) || sub.selectedCount > 0)
          .map((sub) => ({ main, sub })),
      ),
    [openMains, activeSubs],
  )

  const query = search.trim().toLowerCase()
  const matchesSearch = useCallback(
    (rep: ReportRow) =>
      !query || (rep.nameTh ?? '').toLowerCase().includes(query) || (rep.table ?? '').toLowerCase().includes(query),
    [query],
  )

  // -------- selection mutation — ทุกทางเข้าเรียกฟังก์ชันชุดนี้เท่านั้น
  const applyKeys = useCallback((keys: string[], checked: boolean) => {
    setSelected((prev) => {
      const next = new Set(prev)
      for (const key of keys) {
        if (checked) next.add(key)
        else next.delete(key)
      }
      return next
    })
  }, [])

  const toggleKeys = useCallback(
    (keys: string[]) => {
      if (keys.length === 0) return
      const allSelected = keys.every((k) => selected.has(k))
      applyKeys(keys, !allSelected)
      if (!allSelected) setActiveKey(keys[0])
      else setActiveKey((cur) => (cur && keys.includes(cur) ? null : cur))
    },
    [applyKeys, selected],
  )

  const toggleReport = useCallback(
    (key: string) => {
      const willSelect = !selected.has(key)
      setSelected((prev) => {
        const next = new Set(prev)
        if (willSelect) next.add(key)
        else next.delete(key)
        return next
      })
      if (willSelect) setActiveKey(key)
    },
    [selected],
  )

  const toggleActiveMain = useCallback((name: string) => {
    setActiveMains((prev) => {
      const next = new Set(prev)
      if (next.has(name)) next.delete(name)
      else next.add(name)
      return next
    })
  }, [])

  const toggleActiveSub = useCallback((key: string) => {
    setActiveSubs((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }, [])

  // activeKey ต้องชี้ไปยังรายงานที่ถูกเลือกเสมอ (ถ้าไม่มี ให้เป็นตัวแรกที่เลือก)
  useEffect(() => {
    if (activeKey && selected.has(activeKey)) return
    const first = selected.values().next().value
    setActiveKey(first ?? null)
  }, [selected, activeKey])

  const toggleUnit = useCallback((code: string) => {
    setSelectedUnits((prev) => {
      const next = new Set(prev)
      if (next.has(code)) next.delete(code)
      else next.add(code)
      return next
    })
  }, [])

  // -------- run query when filters / active report change
  useEffect(() => {
    if (!activeKey) {
      setResult(null)
      setQueryError(null)
      return
    }
    setLoading(true)
    setQueryError(null)
    const units = selectedUnits.size === allUnitCodes.length ? null : [...selectedUnits]
    postQuery({ key: activeKey, year: year || null, units })
      .then((res) => {
        setResult(res)
      })
      .catch((e: Error) => {
        setResult(null)
        setQueryError(e.message)
      })
      .finally(() => setLoading(false))
  }, [activeKey, year, selectedUnits, allUnitCodes])

  // ผลงานรวม (cockpit gauge) ตามปี + หน่วยที่เลือก — โชว์เสมอ
  useEffect(() => {
    if (!year) {
      setOverview(null)
      return
    }
    const units =
      selectedUnits.size === 0 ? [] : selectedUnits.size === allUnitCodes.length ? null : [...selectedUnits]
    getOverview(year, units)
      .then(setOverview)
      .catch(() => setOverview(null))
  }, [year, selectedUnits, allUnitCodes])

  // -------- ค่าเกจ์หลัก: เฉพาะตัวชี้วัดที่เป็นอัตรา (%/ratio) เท่านั้นที่เฉลี่ยได้
  //          รายงานหน่วยนับ (count) แสดงเป็นรายการแยก ไม่บวกข้ามรายงาน
  const selReports = (overview?.reports ?? []).filter((r) => selected.has(r.reportKey))
  const topAgg = aggregateReports(selReports, selected.size)
  const countReports = selReports
    .filter((r) => (r.unit || 'count') === 'count' && typeof r.value === 'number')
    .sort((a, b) => (b.value as number) - (a.value as number))
  const pctBucket = topAgg.buckets.find((b) => b.unit === '%') ?? null
  const ratioBucket = topAgg.buckets.find((b) => b.unit === 'ratio') ?? null
  const hiddenTitles: Record<string, string> = {
    '%': 'ร้อยละเฉลี่ยของตัวชี้วัดที่เลือก',
    ratio: 'อัตราส่วนเฉลี่ยของตัวชี้วัดที่เลือก',
  }
  const gaugeSubtitle = (b: Bucket): string => {
    if (b.count === 1) {
      const one = selReports.find((r) => (r.unit || 'count') === b.unit)
      return one ? one.name : ''
    }
    return `เฉลี่ย ${b.count} ตัวชี้วัด`
  }
  const noValueCount = selected.size - selReports.length

  const gaugeTree = useMemo(
    () => buildGaugeTree(catalog ?? {}, overview?.reports ?? [], selected),
    [catalog, overview, selected],
  )
  const toggleNode = useCallback((key: string) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }, [])

  if (auth?.authEnabled && !auth.user) {
    return <Login onLogin={handleLogin} busy={loginBusy} error={loginError} />
  }

  return (
    <main className="page">
      <header className="hero">
        <div className="hero-row">
          <div>
            <h1>{meta?.appName ?? 'แดชบอร์ดข้อมูลสุขภาพ CUP ลี้'}</h1>
            <p className="subtitle">เลือกหมวดหมู่ → หมวดย่อย → รายงาน เพื่อดูภาพรวมผลงาน</p>
          </div>
          <div className="hero-actions">
            <span className="pill">
              ใช้ได้ {schemaKeys.size} / {totalCatalogReports} รายงาน
            </span>
            {auth?.user && (
              <button className="btn" onClick={handleLogout}>
                ออกจากระบบ ({auth.user.role})
              </button>
            )}
          </div>
        </div>
      </header>

      {error && (
        <section className="card error">
          <strong>เกิดข้อผิดพลาด</strong>
          <p>{error}</p>
        </section>
      )}

      {/* ---------------- filters ---------------- */}
      <section className="card filter-bar">
        <div className="filter-group">
          <span className="filter-label">ปีงบประมาณ</span>
          <div className="chip-row">
            {YEAR_OPTIONS.map((y) => (
              <button key={y} className={`chip ${y === year ? 'chip-on' : ''}`} onClick={() => setYear(y)}>
                {y}
              </button>
            ))}
          </div>
          {year === '2570' && <span className="hint">{DEFAULT_YEAR_HINT}</span>}
        </div>
        <div className="filter-group filter-group-right">
          <span className="filter-label">
            หน่วยบริการ {selectedUnits.size}/{allUnitCodes.length}
          </span>
          <div className="chip-row">
            <button className="btn" onClick={() => setSelectedUnits(new Set(allUnitCodes))}>
              เลือกทั้งหมด
            </button>
            <button className="btn" onClick={() => setSelectedUnits(new Set())}>
              ล้าง
            </button>
            <button className="btn" onClick={() => setUnitsOpen((v) => !v)}>
              {unitsOpen ? 'ซ่อนรายชื่อ' : 'ดูรายชื่อ'}
            </button>
          </div>
        </div>
      </section>

      {unitsOpen && (
        <section className="card unit-panel">
          {(meta?.units ?? []).map((u) => (
            <label key={u.hospcode} className="unit-item">
              <input type="checkbox" checked={selectedUnits.has(u.hospcode)} onChange={() => toggleUnit(u.hospcode)} />
              <code>{u.hospcode}</code>
              <span>{u.name}</span>
            </label>
          ))}
        </section>
      )}

      {/* ---------------- level 1: หมวดหมู่หลัก ---------------- */}
      <section className="step">
        <div className="step-head">
          <span className="step-badge">ขั้นที่ 1</span>
          <h2>หมวดหมู่หลัก</h2>
          <span className="hint">
            {checkedMains.length}/{mains.length} หมวด · เปิดดู {openMains.length} · เลือกแล้ว {selected.size} รายงาน
          </span>
          <div className="step-actions">
            <button className="btn" onClick={() => applyKeys(allSelectableKeys, true)}>
              เลือกทั้งหมด
            </button>
            <button className="btn" onClick={() => applyKeys(allSelectableKeys, false)}>
              ล้างทั้งหมด
            </button>
            <button
              className="btn"
              onClick={() => setActiveMains(activeMains.size === mains.length ? new Set() : new Set(mains.map((m) => m.name)))}
            >
              {activeMains.size === mains.length ? 'ย่อทั้งหมด' : 'ขยายทั้งหมด'}
            </button>
          </div>
        </div>
        <div className="pick-grid">
          {mains.map((main) => {
            const open = activeMains.has(main.name)
            return (
              <div
                key={main.name}
                role="button"
                tabIndex={0}
                className={`pick-card ${open ? 'pick-open' : ''} ${main.state !== 'none' ? 'pick-selected' : ''}`}
                onClick={() => toggleKeys(main.allKeys)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    toggleKeys(main.allKeys)
                  }
                }}
              >
                <TriCheckbox
                  state={main.state}
                  onChange={() => toggleKeys(main.allKeys)}
                  label={`เลือก ${main.name}`}
                />
                <span className="pick-icon">{iconForMain(main.name)}</span>
                <span className="pick-text">
                  <strong>{main.name}</strong>
                  <small>
                    {main.subs.length} หมวดย่อย · {main.total} รายงาน · ใช้ได้ {main.usableCount}
                    {main.selectedCount > 0 ? ` · เลือกแล้ว ${main.selectedCount}` : ''}
                  </small>
                </span>
                <button
                  type="button"
                  className="caret-btn"
                  aria-label={open ? 'ย่อหมวดย่อย' : 'ขยายหมวดย่อย'}
                  onClick={(e) => {
                    e.stopPropagation()
                    toggleActiveMain(main.name)
                  }}
                >
                  {open ? '▾' : '▸'}
                </button>
              </div>
            )
          })}
        </div>
      </section>

      {/* ---------------- level 2: หมวดย่อย ---------------- */}
      <section className="step">
        <div className="step-head">
          <span className="step-badge">ขั้นที่ 2</span>
          <h2>หมวดหมู่ย่อย</h2>
          <span className="hint">
            {openMains.length === 0
              ? 'คลิกหมวดหมู่หลักเพื่อเปิดหมวดย่อย'
              : `${openMains.length} หมวดหลักที่เปิดอยู่`}
          </span>
        </div>
        {openMains.length === 0 && <div className="card empty small-empty">ยังไม่ได้เปิดหมวดหมู่หลัก</div>}
        {openMains.map((main) => (
          <div className="sub-group" key={main.name}>
            <div className="sub-group-head">
              <span className="sub-group-icon">{iconForMain(main.name)}</span>
              <h3>{main.name}</h3>
              <span className="hint">
                เลือกแล้ว {main.selectedCount}/{main.total} · ใช้ได้ {main.usableCount}
              </span>
              <div className="step-actions">
                <button className="btn" onClick={() => applyKeys(main.allKeys, true)}>
                  เลือกทั้งหมวด
                </button>
                <button className="btn" onClick={() => applyKeys(main.allKeys, false)}>
                  ล้าง
                </button>
                <button className="btn" onClick={() => toggleActiveMain(main.name)}>
                  ย่อ
                </button>
              </div>
            </div>
            <div className="pick-grid sub-grid">
              {main.subs.map((sub) => {
                const open = activeSubs.has(sub.key)
                return (
                  <div
                    key={sub.key}
                    role="button"
                    tabIndex={0}
                    className={`pick-card sub-card ${open ? 'pick-open' : ''} ${sub.state !== 'none' ? 'pick-selected' : ''}`}
                    onClick={() => toggleKeys(sub.allKeys)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        toggleKeys(sub.allKeys)
                      }
                    }}
                  >
                    <TriCheckbox
                      state={sub.state}
                      onChange={() => toggleKeys(sub.allKeys)}
                      label={`เลือก ${sub.name}`}
                    />
                    <span className="pick-icon">{iconForSub(sub.name)}</span>
                    <span className="pick-text">
                      <strong>{sub.name}</strong>
                      <small>
                        {sub.total} รายงาน · ใช้ได้ {sub.usableCount}
                        {sub.selectedCount > 0 ? ` · เลือกแล้ว ${sub.selectedCount}` : ''}
                      </small>
                    </span>
                    <button
                      type="button"
                      className="caret-btn"
                      aria-label={open ? 'ย่อรายการรายงาน' : 'ขยายรายการรายงาน'}
                      onClick={(e) => {
                        e.stopPropagation()
                        toggleActiveSub(sub.key)
                      }}
                    >
                      {open ? '▾' : '▸'}
                    </button>
                  </div>
                )
              })}
            </div>
          </div>
        ))}
      </section>

      {/* ---------------- level 3: รายงาน ---------------- */}
      <section className="step">
        <div className="step-head">
          <span className="step-badge">ขั้นที่ 3</span>
          <h2>รายงาน</h2>
          <span className="hint">
            {openSubList.length === 0 ? 'คลิกหมวดหมู่ย่อยเพื่อเปิดรายการรายงาน' : `${openSubList.length} หมวดย่อยที่เปิดอยู่`}
          </span>
          <div className="step-actions">
            <input
              className="search search-inline"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="ค้นหาชื่อรายงาน หรือชื่อตาราง…"
            />
          </div>
        </div>
        {openSubList.length === 0 && <div className="card empty small-empty">ยังไม่ได้เปิดหมวดหมู่ย่อย</div>}

        {openSubList.map(({ main, sub }) => {
          const rows = sub.reports.filter(matchesSearch)
          if (query.length > 0 && rows.length === 0) return null
          return (
            <div className="sub-block block-open" key={sub.key}>
              <div className="sub-block-head">
                <TriCheckbox
                  state={sub.state}
                  onChange={() => toggleKeys(sub.allKeys)}
                  label={`เลือกทั้งหมดใน ${sub.name}`}
                />
                <button type="button" className="block-title" onClick={() => toggleActiveSub(sub.key)} title="ย่อรายการ">
                  <span>{iconForSub(sub.name)}</span>
                  <strong>{sub.name}</strong>
                  <small>
                    {main.name} · เลือกแล้ว {sub.selectedCount}/{sub.total} · ใช้ได้ {sub.usableCount}
                  </small>
                </button>
                <span className="block-actions">
                  <button className="btn" onClick={() => applyKeys(sub.allKeys, true)}>
                    เลือกทั้งหมด
                  </button>
                  <button className="btn" onClick={() => applyKeys(sub.allKeys, false)}>
                    ล้าง
                  </button>
                  <button className="btn" onClick={() => toggleActiveSub(sub.key)}>
                    ย่อ
                  </button>
                </span>
              </div>
              <div className="report-list">
                {rows.map((rep, i) => {
                  const key = rep.reportKey
                  const usable = schemaKeys.has(key)
                  const checked = selected.has(key)
                  return (
                    <div key={key} className={`report-row ${checked ? 'row-on' : ''}`}>
                      <span className="row-num">{i + 1}</span>
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleReport(key)}
                        aria-label={`เลือก ${rep.nameTh ?? key}`}
                      />
                      <code className="table-chip">{rep.table}</code>
                      <button
                        type="button"
                        className={`row-name ${usable ? '' : 'row-name-off'}`}
                        onClick={() => usable && setActiveKey(key)}
                        title={usable ? rep.nameTh : 'ยังไม่มี schema สำหรับรายงานนี้'}
                      >
                        {rep.nameTh ?? key}
                      </button>
                      {!usable ? (
                        <span className="badge-off">ไม่มี schema</span>
                      ) : noDataKeys.has(key) ? (
                        <span className="badge-off">ไม่มีข้อมูลใน DB</span>
                      ) : (
                        checked && <span className="badge-on">เลือก</span>
                      )}
                    </div>
                  )
                })}
                {rows.length === 0 && <div className="empty-row">ไม่พบรายงานที่ตรงกับคำค้น</div>}
              </div>
            </div>
          )
        })}
        {openSubList.length > 0 && (
          <p className="hint">
            รายงานที่ยังไม่มี schema จะแสดงแบบจางและเลือกไม่ได้ · คลิกการ์ดหมวดเพื่อเปิด/ปิดรายการ
          </p>
        )}
      </section>

      {/* ---------------- selection summary ---------------- */}
      <section className="card select-summary">
        <div className="summary-head">
          <h2>สรุปการเลือก</h2>
          <div className="chip-row">
            <button className="btn" onClick={() => applyKeys(allSelectableKeys, true)}>
              เลือกทั้งหมด ({allSelectableKeys.length})
            </button>
            <button className="btn" onClick={() => applyKeys(allSelectableKeys, false)}>
              ล้าง
            </button>
          </div>
        </div>
        <p className="summary-line">
          ปีงบประมาณ <strong>{year || '–'}</strong> · หน่วยบริการ{' '}
          <strong>
            {selectedUnits.size}/{allUnitCodes.length}
          </strong>{' '}
          · เลือกแล้ว <strong>{selected.size}</strong> รายงาน
          {noValueCount > 0 && <span className="warn"> · อีก {noValueCount} รายงานยังไม่มีข้อมูลในปีนี้</span>}
        </p>
        {selected.size > 0 && (
          <div className="tag-list">
            {[...selected].map((key) => {
              const info = reportIndex.get(key)
              return (
                <span className="tag" key={key}>
                  <code>{info?.table ?? key}</code>
                  <span className="tag-name">{info?.name ?? key}</span>
                  <button type="button" className="tag-x" onClick={() => applyKeys([key], false)} aria-label="ลบ">
                    ×
                  </button>
                </span>
              )
            })}
          </div>
        )}
      </section>

      {/* ---------------- gauges ---------------- */}
      <section className="step">
        <div className="step-head">
          <span className="step-badge">ภาพรวม</span>
          <h2>เกจ์ผลงาน</h2>
          <span className="hint">ร้อยละ/อัตราส่วนใช้ค่าเฉลี่ย · รายงานหน่วยนับแสดงแยกรายการ (ไม่รวมยอด) · ปี {overview?.year ?? year ?? '–'}</span>
        </div>
        {selected.size === 0 && (
          <div className="card">
            <OverviewGauge
              title="ไม่เลือกรายงาน"
              subtitle="กรุณาเลือกรายงานจากรายการด้านบน"
              value={null}
              footer={`ปี ${overview?.year ?? '–'}`}
              height={320}
            />
          </div>
        )}

        {selected.size > 0 && topAgg.buckets.length === 0 && countReports.length === 0 && (
          <div className="card">
            <OverviewGauge
              title={`รายงานที่เลือก (${selected.size})`}
              subtitle="รายงานที่เลือกยังไม่มีข้อมูลในปีนี้"
              value={null}
              footer={`ปี ${overview?.year ?? '–'} · ${selected.size} รายงาน`}
              height={320}
            />
          </div>
        )}

        {(pctBucket || ratioBucket) && (
          <div className={`gauge-grid top-gauges ${topAgg.buckets.length === 1 ? 'single' : ''}`}>
            {[pctBucket, ratioBucket].filter((b): b is Bucket => b !== null).map((b) => (
              <div className="card" key={b.unit}>
                <OverviewGauge
                  title={hiddenTitles[b.unit] ?? UNIT_LABEL[b.unit] ?? b.unit}
                  subtitle={gaugeSubtitle(b)}
                  value={b.value}
                  unit={b.unit}
                  footer={`ปี ${overview?.year ?? '–'} · ${b.count} ตัวชี้วัด · ${selectedUnits.size}/${allUnitCodes.length} หน่วย`}
                  height={320}
                />
              </div>
            ))}
          </div>
        )}

        {countReports.length > 0 && (
          <div className="card count-panel">
            <div className="count-head">
              <h3>รายงานหน่วยนับ ({countReports.length})</h3>
              <span className="hint">
                ตัวชี้วัดคนละเรื่องกัน จึงแสดงแยกรายงาน ไม่รวมยอดข้ามรายงาน
              </span>
            </div>
            <div className="count-list">
              {countReports.map((r) => (
                <div className="count-row" key={r.reportKey}>
                  <span className="count-name" title={r.name}>
                    {r.name}
                  </span>
                  <strong className="count-value">{(r.value as number).toLocaleString('th-TH')}</strong>
                </div>
              ))}
            </div>
          </div>
        )}

        {gaugeTree.length > 0 && (
          <GaugeDrill nodes={gaugeTree} expanded={expanded} onToggle={toggleNode} activeReport={selReports[0] ?? null} />
        )}
        {loading && <div className="loading">กำลังโหลด…</div>}
        {queryError && !loading && (
          <div className="card empty small-empty">
            รายงานที่กำลังดูอยู่ยังดึงข้อมูลไม่ได้: {queryError}
          </div>
        )}
        {result && <Overview result={result} />}
        {!result && !loading && !queryError && <div className="card empty">เลือกรายงานจากรายการด้านบนเพื่อดูภาพรวม</div>}
        <div className="disclaimer">
          <p>
            หมายเหตุ: เกจ์แสดงเฉพาะตัวชี้วัดที่เป็นอัตรา (ร้อยละ/อัตราส่วน) โดยใช้ค่าเฉลี่ยของรายงานที่เลือก ·
            รายงานหน่วยนับ (จำนวนคน/ครั้ง/มูลค่า) แสดงแยกรายการด้านบน เพราะเป็นตัวชี้วัดคนละเรื่องกัน
            การบวกหรือเฉลี่ยข้ามรายงานจะทำให้ค่าผิดความหมาย ·
            Overall คำนวณจากหน่วยบริการในขอบเขต CUP ลี้ทั้ง {result?.scope.units ?? '15'} หน่วยที่มีข้อมูล ·
            ไม่ใช่การเทียบกับ HDC · ปี 2570 เป็นปีงบประมาณที่ยังไม่ครบ
          </p>
        </div>
        <footer className="footer">
          <span>basePath: {health?.basePath}</span>
          <span>version: {health?.version}</span>
        </footer>
      </section>
    </main>
  )
}

// ---------------------------------------------------------------- login
function Login({ onLogin, busy, error }: { onLogin: (u: string, p: string) => void; busy: boolean; error: string | null }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  return (
    <main className="page login-page">
      <div className="card login-card">
        <h1>แดชบอร์ดข้อมูลสุขภาพ CUP ลี้</h1>
        <p className="subtitle">กรุณาเข้าสู่ระบบเพื่อดูข้อมูล</p>
        {error && <p className="error-text">{error}</p>}
        <form
          onSubmit={(e) => {
            e.preventDefault()
            onLogin(username, password)
          }}
        >
          <label className="login-field">
            ผู้ใช้
            <input value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
          </label>
          <label className="login-field">
            รหัสผ่าน
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          <button className="btn login-btn" disabled={busy} type="submit">
            {busy ? 'กำลังเข้าสู่ระบบ…' : 'เข้าสู่ระบบ'}
          </button>
        </form>
      </div>
    </main>
  )
}

// ---------------------------------------------------------------- overview
function Overview({ result }: { result: QueryResult }) {
  const primary = result.primaryKpi
  const kpis = result.kpis
  const overall = result.overall
  const selection = result.selection
  const byUnit = result.byUnit

  const [raw, setRaw] = useState<RawResult | null>(null)
  const [rawError, setRawError] = useState<string | null>(null)
  const [rawLoading, setRawLoading] = useState(false)
  const [exporting, setExporting] = useState(false)

  useEffect(() => {
    if (!ENABLE_DETAILS) return
    let alive = true
    setRawLoading(true)
    setRawError(null)
    getRaw(result.reportKey, { year: result.year, units: result.units.selected, pageSize: 50 })
      .then((r) => alive && setRaw(r))
      .catch((e: Error) => alive && setRawError(e.message))
      .finally(() => alive && setRawLoading(false))
    return () => {
      alive = false
    }
  }, [result])

  const exportCsv = useCallback(async () => {
    setExporting(true)
    try {
      const first = await getRaw(result.reportKey, { year: result.year, units: result.units.selected, pageSize: 1000 })
      const columns = first.columns
      const rows: Record<string, unknown>[] = [...first.rows]
      for (let page = 2; page <= first.pages; page++) {
        const next = await getRaw(result.reportKey, { year: result.year, units: result.units.selected, page, pageSize: 1000 })
        rows.push(...next.rows)
      }
      const esc = (v: unknown) => {
        const s = v == null ? '' : String(v)
        return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
      }
      const csv = [columns.join(','), ...rows.map((r) => columns.map((c) => esc(r[c])).join(','))].join('\n')
      const blob = new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8;' })
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = `${result.reportKey}-${result.year}.csv`
      a.click()
      URL.revokeObjectURL(a.href)
    } catch (e) {
      setRawError(e instanceof Error ? e.message : String(e))
    } finally {
      setExporting(false)
    }
  }, [result])

  const periodLabels = result.periods.map((p) => p.replace(/^q/i, 'Q'))
  const trendOverall = result.periods.map((p) => overall.periodKpis[p]?.[primary]?.value ?? null)
  const trendSelection = result.periods.map((p) => selection.periodKpis[p]?.[primary]?.value ?? null)

  const primaryDef = kpis.find((k) => k.id === primary)

  const chartData = useMemo(() => {
    const names = byUnit.map((u) => u.name || u.hospcode)
    const values = byUnit.map((u) => u.kpis[primary]?.value ?? null)
    return { names, values }
  }, [byUnit, primary])

  const fmt = (v: KpiValue | undefined): string => {
    if (!v || v.value == null) return '–'
    return v.value.toLocaleString('th-TH', { maximumFractionDigits: v.decimals })
  }
  const deltaCls = (v: KpiValue | undefined): string => {
    if (!v || v.delta == null) return ''
    const better = v.direction === 'higher_better' ? v.delta > 0 : v.direction === 'lower_better' ? v.delta < 0 : false
    return better ? 'delta-good' : v.delta === 0 ? 'delta-0' : 'delta-bad'
  }

  return (
    <>
      <div className="card report-head">
        <h2>{result.reportName || result.reportKey}</h2>
        <p className="hint">
          ปี {result.year} · {result.scope.units} หน่วยในขอบเขต (มีข้อมูล {result.scope.hasData} · ไม่มี {result.scope.noData}) · กลุ่มที่เลือก {result.units.selected.length} หน่วย
        </p>
      </div>

      <div className="grid">
        {kpis.map((k) => {
          const ov = overall.kpis[k.id]
          const sel = selection.kpis[k.id]
          return (
            <div className="card" key={k.id}>
              <span className="label">{k.label}</span>
              <strong>{fmt(ov)}</strong>
              <span className="hint">
                กลุ่มที่เลือก {fmt(sel)}
                {sel?.smallSample ? ' · n น้อย' : ''}
              </span>
            </div>
          )
        })}
      </div>

      {ENABLE_DETAILS && (
      <div className="card">
        <h2>เปรียบเทียบรายหน่วย vs Overall</h2>
        <div className="table-wrap">
          <table className="compare">
            <thead>
              <tr>
                <th>หน่วย</th>
                {kpis.map((k) => (
                  <th key={k.id}>
                    {k.label}
                    <span className="th-sub">Overall {k.unit === '%' ? '%' : ''}</span>
                  </th>
                ))}
                <th>มีข้อมูล</th>
              </tr>
            </thead>
            <tbody>
              <tr className="overall-row">
                <td>Overall (ทั้ง {result.scope.units} หน่วย)</td>
                {kpis.map((k) => (
                  <td key={k.id}>
                    <span className="value">{fmt(overall.kpis[k.id])}</span>
                    {overall.kpis[k.id]?.gap != null && (
                      <span className={`gap ${(overall.kpis[k.id]?.gap ?? 0) < 0 ? 'delta-bad' : 'delta-good'}`}>gap {overall.kpis[k.id]?.gap}</span>
                    )}
                  </td>
                ))}
                <td>{result.scope.hasData}/{result.scope.units}</td>
              </tr>
              <tr className="selection-row">
                <td>กลุ่มที่เลือก ({result.units.selected.length} หน่วย)</td>
                {kpis.map((k) => (
                  <td key={k.id}>
                    <span className="value">{fmt(selection.kpis[k.id])}</span>
                    {selection.kpis[k.id]?.gap != null && (
                      <span className="gap">gap {selection.kpis[k.id]?.gap}</span>
                    )}
                  </td>
                ))}
                <td>{result.units.selected.length}</td>
              </tr>
              {byUnit.map((u) => (
                <tr key={u.hospcode} className={u.hasData ? '' : 'nodata-row'}>
                  <td>
                    <code>{u.hospcode}</code> {u.name}
                  </td>
                  {kpis.map((k) => {
                    const v = u.kpis[k.id]
                    return (
                      <td key={k.id}>
                        <span className="value">{fmt(v)}</span>
                        {v?.delta != null && <span className={`delta ${deltaCls(v)}`}>{v.delta > 0 ? '+' : ''}{v.delta}</span>}
                        {v?.smallSample && <span className="small">n&nbsp;น้อย</span>}
                      </td>
                    )
                  })}
                  <td>{u.hasData ? 'มี' : '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      )}

      {primaryDef && ENABLE_DETAILS && (
        <div className="card">
          <h2>แนวโน้ม {primaryDef.label} รายหน่วยเทียบ Overall</h2>
          <OverviewChart
            unitNames={chartData.names}
            unitValues={chartData.values}
            overallValue={overall.kpis[primary]?.value ?? null}
            selectionValue={selection.kpis[primary]?.value ?? null}
            kpiLabel={primaryDef.label}
            decimals={primaryDef.decimals}
          />
        </div>
      )}

      {result.periods.length > 1 && primaryDef && ENABLE_DETAILS && (
        <div className="card">
          <h2>แนวโน้ม {primaryDef.label} รายไตรมาส</h2>
          <TrendChart
            labels={periodLabels}
            overall={trendOverall}
            selection={trendSelection}
            kpiLabel={primaryDef.label}
            decimals={primaryDef.decimals}
          />
        </div>
      )}

      {ENABLE_DETAILS && (
      <div className="card raw-card">
        <div className="raw-head">
          <h2>ข้อมูลดิบ</h2>
          <div className="filter-row">
            <span className="hint">
              {raw?.total ?? 0} แถว · อัปเดตล่าสุด {raw?.meta.lastRefreshed ? raw.meta.lastRefreshed.slice(0, 10) : '–'}
            </span>
            <button className="btn" onClick={exportCsv} disabled={exporting}>
              {exporting ? 'กำลังส่งออก…' : 'Export CSV'}
            </button>
          </div>
        </div>
        {rawError && <p className="hint error-text">{rawError}</p>}
        {rawLoading && <p className="hint">กำลังโหลด…</p>}
        {raw && !rawLoading && (
          <div className="table-wrap raw-table">
            <table className="compare">
              <thead>
                <tr>
                  {raw.columns.map((c) => (
                    <th key={c}>{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {raw.rows.map((row, i) => (
                  <tr key={i}>
                    {raw.columns.map((c) => (
                      <td key={c}>{row[c] == null ? '–' : String(row[c])}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      )}
    </>
  )
}
