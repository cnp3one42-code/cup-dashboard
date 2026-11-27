# M1 Report — Schema layer + KPI engine + หน้าภาพรวม (pilot: colon)

> ชุดงาน M1 ตาม PRD §5–§8 โดยเริ่มจากรายงานนำร่อง **ผลคัดกรองมะเร็งลำไส้ใหญ่ด้วยวิธี FIT test** (`s_colon_screen_w`) เพื่อพิสูจน์ท่อทั้งหมดก่อนขยาย schema รายงานอื่น

## สิ่งที่ทำเสร็จ

### 1. Schema layer + validator (`backend/app/schemas.py`)
- โหลด `config/schemas/*.json` (รูปแบบ `{schemaVersion, mainCategory, reports[]}`) รวมเป็น map `reportKey → schema`
- Validator ตาม PRD §6.4: reportKey มีใน catalog, table ตรงกับ catalog + มีใน DB, ทุกฟิลด์ที่อ้างมีใน collection (เทียบตัวอย่าง 50 แถว), สูตร KPI ผ่าน whitelist parser (`backend/app/formula.py` — ใช้ `ast` ตรวจ อนุญาตเฉพาะตัวเลข / `num` / `den` / `+ - * / ( )`, **ไม่ใช้ `eval`**), `direction` enum, `primaryKpi` มีใน kpis, `periods.id` ไม่ซ้ำ
- `GET /api/reports/{key}` → schema + `validation{ok, errors}` + `coverage.rowsByYear`
- `GET /api/admin/schemas` (+ `POST .../reload`) — ดู/โหลด schema ใหม่ (เฉพาะ admin)

### 2. Schema นำร่อง `config/schemas/service-plan.json`
- `reportKey=rk-adcdfe5b759c`, KPI `tested` (num+den) และ `pos_rate` (num/(num+den)*100)
- ตัวเลข 2569 ยืนยันตรงกับ PRD: FIT+=**97**, FIT−=**499**, tested=**596**, pos_rate=**16.3%** (มีข้อมูล 12/15 หน่วย)

### 3. KPI engine (`backend/app/query.py`) — aggregation-first
- pipelineเดียว: `$match` (b_year รองรับ string/number, hospcode ในขอบเขต 15 หน่วย, rowFilter) → `$group` by hospcode, รวมแต่ละฟิลด์ด้วย `$convert` เป็น long (**โค้ดเดิมเจอ fit* ปน string/int → $sum ล้ม; แก้ด้วย onError/onNull=0**)
- Python รวมเป็น pooled (ทั้งระบบ / กลุ่มที่เลือก / รายไตรมาส), ประเมินสูตรด้วย whitelist evaluator, delta เทียบ Overall, gap-to-target, smallSample (den < 30), hasData (หน่วยไม่มีข้อมูล = `false`, ไม่ใช่ 0)
- `POST /api/query` — ตรวจแล้ว: ทั้ง 15 หน่วย 2569 → 97/499/16.3%; เลือก 3 หน่วย → pooled 22/124; key ไม่มี → 400 ภาษาไทย; ~100ms

### 4. หน้าภาพรวม (frontend, ECharts)
- เมนู tree 3 ระดับ (หมวดหลัก→หมวดย่อย→รายงาน) — multi-select, เลือกพ่อ=เลือกใบ, indeterminate, ค้นหา, เลือก/ล้างทั้งหมด
- ตัวกรอง: ปี (default 2569) + หน่วยบริการ 15 หน่วย
- ตาราง compact เปรียบเทียบ: **Overall (ทั้งระบบ)** | กลุ่มที่เลือก | Δ | Gap | จำนวนหน่วยมีข้อมูล — Overall แสดงเสมอแม้เลือกบางหน่วย
- กราฟ grouped bar รายหน่วยเทียบ Overall (markLine) + ป้าย disclaimer (15 หน่วย / ไม่เทียบ HDC / 2570=ปีไม่ครบ)
- `frontend/src/api.ts` อ่าน `basePath` จาก `/api/health` แบบ dynamic (base path ต่างกันตาม env)

### 5. Drill-down + raw + export (`GET /api/raw/{key}`)
- แนวโน้มไตรมาส q1–q4 (Overall vs กลุ่มที่เลือก) จาก `overall/selection.periodKpis`
- ตารางข้อมูลดิบ paginated พร้อม metadata (`_refreshed_at`, `date_com`, คอลัมน์ `hospcode/areacode/b_year`)
- Export CSV ตามตัวกรองปัจจุบัน (client-side, **UTF-8 BOM** เปิด Excel แล้วภาษาไทยไม่เพี้ยน)

### 6. Auth viewer/admin + เก็บงานค้าง (`backend/app/auth.py`)
- Login/me/logout, session cookie httpOnly + SameSite=Lax, path = base path
- `AUTH_ENABLED=true` (ใน `.env`) บังคับเข้าสู่ระบบ; viewer เรียก `/api/admin/*` → **403**; admin เท่านั้น reload schema
- รหัสแยก viewer/admin จาก env (`VIEWER_PASSWORD`, `ADMIN_PASSWORD`), เซสชัน HMAC กับ `SESSION_SECRET`
- **SPA fallback**: mount แบบ `SPAStaticFiles` คืน `index.html` สำหรับ path ลึก → refresh ไม่ 404
- **APP_PORT**: `python -m backend.app.main` อ่านพอร์ตจาก env (ยืนยัน bind ตาม `APP_PORT`)

## วิธีรัน
```bash
# backend (อ่าน .env — AUTH_ENABLED=true, viewer123/admin123, port 8010)
.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8010 --reload
# หรืออ่านพอร์ตจาก .env:
.venv/bin/python -m backend.app.main

# frontend build (base ต้องตรงกับ APP_BASE_PATH)
cd frontend && VITE_BASE_PATH=/cup-dashboard npm run build
```

เปิด `http://127.0.0.1:8010/cup-dashboard/` → เข้าสู่ระบบด้วย `viewer/viewer123` หรือ `admin/admin123`

## ข้อควรทราบ / งานค้าง
- **env override**: `config.py` ใช้ `load_dotenv(override=False)` → ค่า env ที่ export ใน shell จะชนะ `.env` (เช่น sandbox มี `APP_BASE_PATH=/cupli-dashboard`, `MONGO_URI=mongodb_trixie`). ต้องการให้ `.env` คุมเสมอ ควรใช้ `override=True` หรือไม่ export ตัวแปรซ้ำ
- **sandbox เปิดเซิร์ฟเวอร์ค้างไม่ได้** (process ถูก reap) → ต้องรัน uvicorn ในเทอร์มินัลจริง
- Schema ยังมีแค่รายงาน colon 1 รายการ; ขยายเพิ่มได้โดยเติม `reports[]` ในไฟล์ schema ตามหมวด
- chart JS ใหญ่ (~700 kB) — ยังไม่ code-split (M4/optimization)
- ผู้ดูแลยังไม่มี endpoint CRUD schema ผ่าน UI (M3) — ปัจจุบัน reload ผ่าน API เท่านั้น