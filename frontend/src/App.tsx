import { useEffect, useState } from 'react'

type Unit = { hospcode: string; name: string }

type Meta = {
  appName: string
  version: string
  basePath: string
  bYears: string[]
  defaultYear: string
  units: Unit[]
  coverage: {
    configuredReports: number
    totalReports: number | null
    tablesInCatalog: number | null
    tablesInDb: number | null
  }
  catalogCounts: {
    rows?: number
    reports?: number
    mainCategories?: number
    subCategories?: number
    uniqueTables?: number
    units?: number
  }
  catalogGeneratedAt: string | null
}

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const base = import.meta.env.BASE_URL.endsWith('/') ? import.meta.env.BASE_URL : `${import.meta.env.BASE_URL}/`
    const url = `${base}api/meta`
    fetch(url)
      .then((res) => {
        if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
        return res.json() as Promise<Meta>
      })
      .then(setMeta)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : String(err)))
  }, [])

  return (
    <main className="page">
      <header className="hero">
        <h1>{meta?.appName ?? 'แดชบอร์ดข้อมูลสุขภาพ CUP ลี้'}</h1>
        <p className="subtitle">
          M0 skeleton · backend + config + catalog + DB survey พร้อมแล้ว
        </p>
      </header>

      {error && (
        <section className="card error">
          <strong>เชื่อมต่อ API ไม่ได้</strong>
          <p>{error}</p>
          <p className="hint">
            ตรวจว่า backend รันที่พอร์ต 8010 และตั้ง `APP_BASE_PATH=/cupli-dashboard`
          </p>
        </section>
      )}

      {meta && (
        <>
          <section className="grid">
            <div className="card">
              <span className="label">ปีงบประมาณ</span>
              <strong>{meta.bYears.length} ปี</strong>
              <span className="hint">
                {meta.bYears[0]}–{meta.bYears[meta.bYears.length - 1]} · ค่าเริ่มต้น {meta.defaultYear}
              </span>
            </div>
            <div className="card">
              <span className="label">หน่วยบริการ</span>
              <strong>{meta.units.length} หน่วย</strong>
              <span className="hint">ขอบเขต CUP ลี้ (Overall ใช้ทั้ง 15 หน่วย)</span>
            </div>
            <div className="card">
              <span className="label">รายงานใน catalog</span>
              <strong>{meta.catalogCounts.reports ?? '–'}</strong>
              <span className="hint">
                {meta.catalogCounts.uniqueTables ?? '–'} ตาราง · {meta.catalogCounts.mainCategories ?? '–'} หมวดหลัก ·{' '}
                {meta.catalogCounts.subCategories ?? '–'} หมวดย่อย
              </span>
            </div>
            <div className="card">
              <span className="label">ตารางที่มีข้อมูลใน DB</span>
              <strong>
                {meta.coverage.tablesInDb ?? '–'} / {meta.coverage.tablesInCatalog ?? '–'}
              </strong>
              <span className="hint">จากผล survey (อ่านอย่างเดียว)</span>
            </div>
          </section>

          <section className="card">
            <h2>รายชื่อหน่วยบริการ ({meta.units.length})</h2>
            <ul className="units">
              {meta.units.map((unit) => (
                <li key={unit.hospcode}>
                  <code>{unit.hospcode}</code>
                  <span>{unit.name}</span>
                </li>
              ))}
            </ul>
          </section>

          <footer className="footer">
            <span>basePath: {meta.basePath}</span>
            <span>version: {meta.version}</span>
            <span>catalog: {meta.catalogGeneratedAt ?? '–'}</span>
          </footer>
        </>
      )}
    </main>
  )
}
