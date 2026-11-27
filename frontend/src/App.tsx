import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import OverviewChart from './OverviewChart'
import OverviewGauge from './OverviewGauge'
import TrendChart from './TrendChart'
import { getCatalog, getHealth, getMe, getMeta, getOverview, getRaw, getSchemas, postLogin, postLogout, postQuery, type AuthMe, type Catalog, type KpiValue, type Meta, type OverviewResult, type QueryResult, type RawResult } from './api'

const DEFAULT_YEAR_HINT = '2570 = ปีงบประมาณที่ยังไม่ครบ'

// รายละเอียดขั้นลึก (ตารางรายหน่วย, กราฟแนวโน้ม, ข้อมูลดิบ) ยังไม่เปิดใช้งาน — เปิดได้เมื่อต้องการ
const ENABLE_DETAILS = false

// ---------------------------------------------------------------- menu tree
// Only reports that have a configured schema are usable, so the menu shows
// just those (catalog lists ~1100 reports, of which a subset has a schema).
function collectReportKeys(catalog: Catalog, schemaKeys: Set<string>): string[] {
  const keys: string[] = []
  for (const main of catalog.menu ?? []) {
    for (const sub of main.subs ?? []) {
      for (const rep of sub.reports ?? []) {
        const key = rep.reportKey as string | undefined
        if (key && schemaKeys.has(key)) keys.push(key)
      }
    }
  }
  return keys
}

export default function App() {
  const [auth, setAuth] = useState<AuthMe | null>(null)
  const [health, setHealth] = useState<{ basePath: string; version: string } | null>(null)
  const [meta, setMeta] = useState<Meta | null>(null)
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [schemaKeys, setSchemaKeys] = useState<Set<string>>(new Set())
  const [overview, setOverview] = useState<OverviewResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [activeKey, setActiveKey] = useState<string | null>(null)
  const [selectedUnits, setSelectedUnits] = useState<Set<string>>(new Set())
  const [year, setYear] = useState<string>('')
  const [result, setResult] = useState<QueryResult | null>(null)
  const [loading, setLoading] = useState(false)

  const searchRef = useRef<HTMLInputElement>(null)

  // -------- auth gate
  const [loginError, setLoginError] = useState<string | null>(null)
  const [loginBusy, setLoginBusy] = useState(false)
  const loadAppData = useCallback(async () => {
    try {
      const [m, c, s] = await Promise.all([getMeta(), getCatalog(), getSchemas()])
      const keys = new Set(s.reports.map((r) => r.reportKey))
      setSchemaKeys(keys)
      setMeta(m)
      setCatalog(c)
      setYear(m.defaultYear || '')
      setSelectedUnits(new Set(m.units.map((u) => u.hospcode)))
      const usable = collectReportKeys(c, keys)
      if (usable.length > 0) {
        setSelected(new Set([usable[0]]))
        setActiveKey(usable[0])
      }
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
  }, [])

  const allKeys = useMemo(() => collectReportKeys(catalog ?? {}, schemaKeys), [catalog, schemaKeys])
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

  // -------- run query when filters / active report change
  useEffect(() => {
    if (!activeKey) {
      setResult(null)
      return
    }
    setLoading(true)
    const units = selectedUnits.size === allUnitCodes.length ? null : [...selectedUnits]
    postQuery({ key: activeKey, year: year || null, units })
      .then(setResult)
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false))
  }, [activeKey, year, selectedUnits, allUnitCodes])

  // ผลงานรวม (cockpit gauge) ตามปี + หน่วยที่เลือก — โชว์เสมอ (permanent)
  useEffect(() => {
    if (!year) {
      setOverview(null)
      return
    }
    // null = ทุกหน่วย, [] = ไม่เลือกหน่วยใด, มิฉะนั้น = กลุ่มที่เลือก
    const units =
      selectedUnits.size === 0 ? [] : selectedUnits.size === allUnitCodes.length ? null : [...selectedUnits]
    getOverview(year, units)
      .then(setOverview)
      .catch(() => setOverview(null))
  }, [year, selectedUnits, allUnitCodes])

  const toggleUnit = useCallback(
    (code: string) => {
      setSelectedUnits((prev) => {
        const next = new Set(prev)
        if (next.has(code)) next.delete(code)
        else next.add(code)
        return next
      })
    },
    [],
  )

  const toggleReport = useCallback(
    (key: string) => {
      setSelected((prev) => {
        const next = new Set(prev)
        if (next.has(key)) next.delete(key)
        else next.add(key)
        return next
      })
      setActiveKey(key)
    },
    [],
  )

  const toggleMain = useCallback(
    (keys: string[], checked: boolean) => {
      setSelected((prev) => {
        const next = new Set(prev)
        for (const k of keys) checked ? next.add(k) : next.delete(k)
        return next
      })
      if (checked && keys.length) setActiveKey(keys[0])
    },
    [],
  )

  const toggleSub = useCallback(
    (keys: string[], checked: boolean) => {
      setSelected((prev) => {
        const next = new Set(prev)
        for (const k of keys) checked ? next.add(k) : next.delete(k)
        return next
      })
      if (checked && keys.length) setActiveKey(keys[0])
    },
    [],
  )

  const query = searchRef.current?.value.toLowerCase() ?? ''

  // ค่าเกจ์หลัก depend on selection state ของรายงาน (None / Some / All) เช่นเดียวกับหน่วย
  // None = 0 (เข็มไม่กระดิก), Some = ค่าเฉลี่ยรายงานที่เลือก, All = ผลงานรวมทุกหมวด
  const selectedReport = overview?.reports.find((r) => r.reportKey === activeKey) ?? null
  const selReports = (overview?.reports ?? []).filter((r) => selected.has(r.reportKey))
  const selValues = selReports.map((r) => r.value).filter((v): v is number => typeof v === 'number')
  const topValue = selValues.length === 0 ? 0 : Math.round((selValues.reduce((a, b) => a + b, 0) / selValues.length) * 10) / 10
  const topTitle =
    selValues.length === 0 ? 'ไม่เลือกรายงาน' : selValues.length === allKeys.length ? 'ผลงานรวมทุกหมวดหมู่' : `รายงานที่เลือก (${selValues.length})`
  const topSubtitle =
    selValues.length === 0 ? 'กรุณาเลือกรายงานจากเมนู' : selectedReport ? selectedReport.name : `เฉลี่ย ${selValues.length} รายงาน`

  if (auth?.authEnabled && !auth.user) {
    return <Login onLogin={handleLogin} busy={loginBusy} error={loginError} />
  }

  return (
    <main className="page">
      <header className="hero">
        <div className="hero-row">
          <div>
            <h1>{meta?.appName ?? 'แดชบอร์ดข้อมูลสุขภาพ CUP ลี้'}</h1>
            <p className="subtitle">ภาพรวมรายงาน Service Plan · เปรียบเทียบ Overall (15 หน่วย) กับกลุ่มที่เลือก</p>
          </div>
          {auth?.user && (
            <button className="btn" onClick={handleLogout}>
              ออกจากระบบ ({auth.user.role})
            </button>
          )}
        </div>
      </header>

      {error && (
        <section className="card error">
          <strong>เกิดข้อผิดพลาด</strong>
          <p>{error}</p>
        </section>
      )}

      <div className="layout">
        {/* ---------------- sidebar: menu + filters ---------------- */}
        <aside className="sidebar">
          <div className="card filter-card">
            <h2>รายงาน</h2>
            <span className="hint">เฉพาะรายงานที่มี schema ({allKeys.length})</span>
            <div className="filter-row">
              <button
                className="btn"
                onClick={() => {
                  setSelected(new Set(allKeys))
                  setActiveKey(null)
                }}
              >
                เลือกทั้งหมด
              </button>
              <button
                className="btn"
                onClick={() => {
                  setSelected(new Set())
                  setActiveKey(null)
                }}
              >
                ล้าง
              </button>
            </div>
            <input ref={searchRef} className="search" placeholder="ค้นหารายงาน…" />
            <div className="tree">
              {(catalog?.menu ?? []).map((main, mi) => {
                const mainKeys = (main.subs ?? [])
                  .flatMap((s) => (s.reports ?? []).map((r) => r.reportKey).filter(Boolean) as string[])
                  .filter((k) => schemaKeys.has(k))
                if (mainKeys.length === 0) return null
                const mainChecked = mainKeys.every((k) => selected.has(k))
                const mainIndet = mainKeys.some((k) => selected.has(k)) && !mainChecked
                const hiddenMain = query && !(main.main ?? '').toLowerCase().includes(query)
                return (
                  <div className="tree-node" key={mi}>
                    <label className={`tree-label ${mainIndet ? 'indet' : ''}`}>
                      <input
                        type="checkbox"
                        checked={mainChecked}
                        ref={(el) => el && (el.indeterminate = mainIndet)}
                        onChange={(e) => toggleMain(mainKeys, e.target.checked)}
                      />
                      <span className="tree-caret">▾</span>
                      <span className={hiddenMain ? 'dim' : ''}>{main.main}</span>
                    </label>
                    <div className="tree-children">
                      {(main.subs ?? []).map((sub, si) => {
                        const subReports = (sub.reports ?? [])
                          .map((r) => r.reportKey)
                          .filter(Boolean) as string[]
                        const usableSub = subReports.filter((k) => schemaKeys.has(k))
                        if (usableSub.length === 0) return null
                        if (subReports.length === 0) return null
                        const subChecked = usableSub.every((k) => selected.has(k))
                        const subIndet = usableSub.some((k) => selected.has(k)) && !subChecked
                        const matchesSub = query && (sub.sub ?? '').toLowerCase().includes(query)
                        if (hiddenMain && !matchesSub) return null
                        return (
                          <div className="tree-node" key={si}>
                            <label className={`tree-label sub ${subIndet ? 'indet' : ''}`}>
                              <input
                                type="checkbox"
                                checked={subChecked}
                                ref={(el) => el && (el.indeterminate = subIndet)}
                                onChange={(e) => toggleSub(usableSub, e.target.checked)}
                              />
                              <span className="sub-title">{sub.sub}</span>
                            </label>
                            <div className="tree-children">
                              {(sub.reports ?? []).map((rep, ri) => {
                                const key = rep.reportKey as string | undefined
                                if (!key || !schemaKeys.has(key)) return null
                                if (query && !(rep.nameTh ?? '').toLowerCase().includes(query) && !matchesSub) return null
                                const active = key === activeKey
                                return (
                                  <label className={`report-item ${active ? 'active' : ''}`} key={ri}>
                                    <input type="checkbox" checked={selected.has(key)} onChange={() => toggleReport(key)} />
                                    <span>{rep.nameTh ?? key}</span>
                                  </label>
                                )
                              })}
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  </div>
                )
              })}
            </div>

            <h2>ปีงบประมาณ</h2>
            <select value={year} onChange={(e) => setYear(e.target.value)}>
              {(meta?.bYears ?? []).map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </select>
            {year === '2570' && <p className="hint">{DEFAULT_YEAR_HINT}</p>}

            <h2>หน่วยบริการ ({selectedUnits.size}/{allUnitCodes.length})</h2>
            <div className="filter-row">
              <button
                className="btn"
                onClick={() => setSelectedUnits(new Set(allUnitCodes))}
              >
                เลือกทั้งหมด
              </button>
              <button className="btn" onClick={() => setSelectedUnits(new Set())}>
                ล้าง
              </button>
            </div>
            <div className="unit-list">
              {(meta?.units ?? []).map((u) => (
                <label key={u.hospcode} className="unit-item">
                  <input type="checkbox" checked={selectedUnits.has(u.hospcode)} onChange={() => toggleUnit(u.hospcode)} />
                  <code>{u.hospcode}</code>
                  <span>{u.name}</span>
                </label>
              ))}
            </div>
          </div>
        </aside>

        {/* ---------------- main panel ---------------- */}
        <section className="content">
          <div className="card">
            <OverviewGauge
              title={topTitle}
              subtitle={topSubtitle}
              value={topValue}
              footer={`ปี ${overview?.year ?? '–'} · ${
                selValues.length === 0
                  ? 'ไม่เลือกรายงาน'
                  : selValues.length === allKeys.length
                  ? 'ทุกหมวด'
                  : `${selValues.length} รายงาน`
              } · ${selectedUnits.size}/${allUnitCodes.length} หน่วย`}
              height={300}
            />
          </div>
          {(overview?.categories ?? []).length > 0 && (
            <div className="gauge-grid">
              {overview!.categories.map((cat) => {
                // เกจ์หมวดสอดคล้องการเลือกรายงาน: เฉพาะรายงานในหมวดที่ถูกเลือก
                const catReports = overview!.reports.filter((r) => r.category === cat.name && selected.has(r.reportKey))
                const catVals = catReports.map((r) => r.value).filter((v): v is number => typeof v === 'number')
                const catValue =
                  catVals.length === 0
                    ? 0
                    : Math.round((catVals.reduce((a, b) => a + b, 0) / catVals.length) * 10) / 10
                return (
                  <div className="card" key={cat.name}>
                    <OverviewGauge
                      title={cat.name}
                      value={catValue}
                      footer={`${catVals.length} รายงานที่เลือก`}
                      highlight={selectedReport?.category === cat.name}
                      height={210}
                    />
                  </div>
                )
              })}
            </div>
          )}
          {loading && <div className="loading">กำลังโหลด…</div>}
          {result && <Overview result={result} />}
          {!result && !loading && (
            <div className="card empty">
              เลือกรายงานจากเมนูด้านซ้ายเพื่อดูภาพรวม
            </div>
          )}
          <div className="disclaimer">
            <p>หมายเหตุ: Overall คำนวณจากหน่วยบริการในขอบเขต CUP ลี้ทั้ง {result?.scope.units ?? '15'} หน่วยที่มีข้อมูล · ไม่ใช่การเทียบกับ HDC · ปี 2570 เป็นปีงบประมาณที่ยังไม่ครบ</p>
          </div>
          <footer className="footer">
            <span>basePath: {health?.basePath}</span>
            <span>version: {health?.version}</span>
          </footer>
        </section>
      </div>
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