# PRD — ระบบเลือกรายงาน (Report Selection & Fetch Orchestration)

| รายการ | ค่า |
|---|---|
| เวอร์ชันเอกสาร | 1.0 |
| วันที่ | 2026-11-27 |
| สถานะ | ใช้งานจริง (as-built) — เอกสารนี้อธิบายพฤติกรรมของโค้ดปัจจุบัน |
| เจ้าของระบบ | ฝ่ายข้อมูล สสจ.ลำพูน |
| ผู้ใช้เอกสาร | ทีม dev ที่ต้องดูแล/ต่อยอดระบบ |
| ขอบเขต | กระบวนการตั้งแต่ผู้ใช้เลือกรายงานบนหน้าเว็บ → ระบบดึงข้อมูล → บันทึกลง MongoDB |

> **เอกสารนี้เป็น "as-built PRD"** — อธิบายอัลกอริทึมที่ใช้งานอยู่จริงในโค้ด ไม่ใช่ข้อเสนอฟีเจอร์ใหม่
> ทุกหัวข้อมี reference ไปยังไฟล์/ฟังก์ชันจริงกำกับ เพื่อให้ dev ตรวจสอบย้อนได้

---

## 1. บริบทและปัญหา

ระบบต้องดึงข้อมูลสุขภาพจาก `https://opendata.moph.go.th/api` ซึ่งมีรายงานมากกว่า 1,000 ตาราง
แต่ละรายงานต้องดึงแยกตาม **ปีงบประมาณ** และต้นทาง **จำกัดอัตราการเรียก (rate limit)** อย่างเข้มงวด

ข้อจำกัดจริงที่หล่อหลอมการออกแบบ:

| ข้อจำกัด | ผลกระทบต่อการออกแบบ |
|---|---|
| มี ~1,058 ตาราง แต่ละตารางต้องดึงแยกปี | จำนวน request = ตาราง × ปี → ต้องมีวิธีเลือกให้แคบลง |
| ต้นทางจำกัด ~5 request/นาที (เจอ 429) | ต้องเว้น 20 วิ/request และมี retry |
| การดึงทั้งชุดใช้เวลาหลายชั่วโมง | ต้อง resume ได้, หยุดได้, ดูความคืบหน้าได้ |
| ข้อมูลปีเก่าไม่เปลี่ยนแล้ว | ต้องไม่ดึงซ้ำโดยเปล่าประโยชน์ (frozen) |
| ข้อมูลปีปัจจุบันเปลี่ยนทุกวัน | ต้องรีเฟรชเป็นรอบ (24 ชม.) |
| ข้อมูลบางตารางไม่มีในต้นทาง (404/400) | ต้องจำและข้ามถาวร ไม่ลองซ้ำทุกวัน |
| ระบบต้องเก็บเฉพาะหน่วยบริการที่รับผิดชอบ | ต้องกรอง hospcode ก่อนบันทึก |
| โปรเซสอาจตายกลางทาง | ต้องไม่ทำให้ข้อมูลเดิมหาย |

---

## 2. เป้าหมาย / ไม่ใช่เป้าหมาย

### เป้าหมาย
1. ให้ผู้ใช้เลือก **ตารางที่ต้องการ × ปีงบประมาณ** ได้ง่ายและรวดเร็ว จากชุดข้อมูล 1,058 ตาราง
2. แปลงการเลือกของมนุษย์เป็น **ชุดงาน (workload) ที่แน่นอน** ส่งให้ backend
3. backend ทำงานซ้ำได้อย่างปลอดภัย (idempotent) — รันกี่ครั้งผลลัพธ์เท่าเดิม
4. ประหยัด request: ไม่ดึงสิ่งที่ไม่จำเป็น ไม่ดึงซ้ำสิ่งที่ยังสด
5. ผู้ใช้เห็นความคืบหน้าและหยุดได้ทุกเมื่อ

### ไม่ใช่เป้าหมาย
1. ไม่ใช่ระบบแสดงผลข้อมูล (นั้นคือโปรเจกต์แดชบอร์ดแยก — ดู `DASHBOARD_CONCEPT.md`)
2. ไม่เลือก "รายงาน" ระดับ report_id — ระบบเลือกที่ระดับ **ตาราง** (เหตุผลใน §6.3)
3. ไม่มีการเลือกข้ามปีแบบละเอียด (เช่น ตาราง A ปี 2569 แต่ตาราง B ปี 2570) — หนึ่งรอบใช้ปีชุดเดียวกันทั้งชุด
4. ไม่มีระบบผู้ใช้/permission ต่อรายงาน — auth มีเพียงชั้น admin เดียว

---

## 3. คำศัพท์

| คำ | ความหมายในระบบนี้ |
|---|---|
| **รายงาน (report)** | แถวหนึ่งใน master table — มีชื่อไทย + ชื่อตารางอังกฤษ |
| **ตาราง (tableName)** | ชื่อตารางต้นทาง เช่น `s_colon_screen_w`; **หน่วยที่แท้จริงของการเลือกและการดึง** |
| **หมวดหมู่หลัก (main category)** | ชั้นที่ 1 เช่น "ข้อมูลตอบสนอง Service Plan" |
| **หมวดหมู่ย่อย (sub category)** | ชั้นที่ 2 เช่น "…สาขามะเร็ง" |
| **หน่วยงาน (work unit)** | คู่ (tableName, year) หนึ่งคู่ = 1 request |
| **รอบ (run)** | การกดเริ่มดึงหนึ่งครั้ง บันทึกใน `_sync_runs` |
| **state** | สถานะของ (tableName, year) หนึ่งคู่ บันทึกใน `_crawl_state` |
| **frozen** | ปีที่ข้อมูลนิ่งแล้ว (ก่อน `frozen_before_year`) ดึงครั้งเดียวพอ |

---

## 4. ภาพรวมสถาปัตยกรรม

```
┌──────────────────────────────────────────────────────────────────┐
│  Browser (vanilla JS, ไม่มี build step)                          │
│                                                                  │
│  index.html + js/app.js                                          │
│   ├─ โหลด config.json (ปี, จังหวัด, ลำดับหมวด)                    │
│   ├─ โหลด /opendata_master_table.csv  → parse → จัดกลุ่ม 3 ชั้น    │
│   ├─ state.selectedYears : Set<number>                           │
│   ├─ state.selectedReports : Set<tableName>  ← หัวใจของการเลือก   │
│   └─ ปุ่ม "เริ่มดึง" → ส่ง WS {command:'start', years, reports}    │
└───────────────────────────┬──────────────────────────────────────┘
                            │ WebSocket
┌───────────────────────────▼──────────────────────────────────────┐
│  Backend (Express + ws, port 3303)                               │
│                                                                  │
│  index.ts                                                        │
│   ├─ validate payload                                            │
│   ├─ busy lock (crawl vs schema)                                 │
│   └─ runJob()                                                    │
│                                                                  │
│  job.service.ts   ← อัลกอริทึมหลัก (skip, process, progress)       │
│   ├─ skipReason()  ← decision tree                               │
│   └─ processOne()  ← state machine ต่อ 1 หน่วยงาน                  │
│                                                                  │
│  api.service.ts   ← rate limit, retry, pagination                │
│  db.service.ts    ← filter, dedupe, write-then-cleanup           │
│  state.service.ts ← _crawl_state, _sync_runs                     │
└───────────────────────────┬──────────────────────────────────────┘
                            │ POST /report_data
                  ┌─────────▼─────────┐        ┌──────────────────────┐
                  │  OpenData MOPH API │        │  MongoDB data_cup_li │
                  └───────────────────┘        └──────────────────────┘
```

---

## 5. แหล่งข้อมูล: master table

**ไฟล์:** `backend/opendata_master_table.csv`
**ขนาดจริง ณ 2026-11-27:** 1,101 แถว / **1,058 ตารางไม่ซ้ำ** / 5 หมวดหมู่หลัก
**Encoding:** UTF-8 with BOM, CRLF, comma-delimited

### 5.1 สคีมา (7 คอลัมน์)

| # | คอลัมน์ | ตัวอย่าง | ใช้ทำอะไร |
|---|---|---|---|
| 0 | หมวดหมู่หลัก | `ข้อมูลตอบสนอง Service Plan` | ชั้นที่ 1 ของ UI |
| 1 | หมวดหมู่ย่อย | `…สาขามะเร็ง` | ชั้นที่ 2 ของ UI |
| 2 | ชื่อรายงาน (English) | `s_colon_screen_w` | **key ของการเลือก** |
| 3 | ชื่อรายงาน (ไทย) | `ผลการคัดกรองมะเร็งลำไส้ใหญ่…` | แสดงผล + ค้นหา |
| 4 | `cat_id` | `59acae7a…` | อ้างอิง API catalog (ยังไม่ใช้ใน UI) |
| 5 | `report_id` | `469` | อ้างอิง API catalog (ยังไม่ใช้ใน UI) |
| 6 | `main_report_id` | `02e75218…` | อ้างอิง API catalog (ยังไม่ใช้ใน UI) |

> ⚠️ **ผู้ใช้ปลายทางอ่านได้แค่ 4 คอลัมน์แรก** — ตัวอ่านทุกตัวในระบบใช้ `values.length >= 4` และเพิกเฉยคอลัมน์ที่เหลือ
> การเพิ่ม 3 คอลัมน์ท้าย (2026-11-26) จึงไม่กระทบพฤติกรรมเดิม แต่เปิดทางให้ต่อยอดในอนาคต

### 5.2 โครงสร้างหมวดหมู่จริง

| หมวดหมู่หลัก | แถว | หมวดย่อย |
|---|---:|---:|
| ข้อมูลตอบสนอง Service Plan | 392 | 17 |
| ส่งเสริมป้องกัน | 271 | 8 |
| การเข้าถึงบริการ | 253 | 12 |
| สถานะสุขภาพ | 166 | 8 |
| ข้อมูลทั่วไป | 19 | 6 |
| **รวม** | **1,101** | **51** |

### 5.3 ตารางที่ซ้ำหลายหมวด (สำคัญต่ออัลกอริทึม)

มี **5 ตาราง** ที่ปรากฏในมากกว่าหนึ่งหมวดหมู่หลัก:

```
s_hygiene_death            → สถานะสุขภาพ | ข้อมูลตอบสนอง Service Plan
s_hygiene_diagnosis        → สถานะสุขภาพ | ข้อมูลตอบสนอง Service Plan
s_anc_hb                   → ส่งเสริมป้องกัน | ข้อมูลตอบสนอง Service Plan
s_psychoactive_coverage    → ส่งเสริมป้องกัน | ข้อมูลตอบสนอง Service Plan
s_mental_group             → ข้อมูลตอบสนอง Service Plan | การเข้าถึงบริการ
```

ผลลัพธ์: `1,101 แถว ≠ 1,058 ตาราง` — ห่างกัน 43 แถว (บางตารางซ้ำมากกว่า 2 ครั้ง เช่น `s_epidem` 9 แถว)

---

## 6. โมเดลการเลือก (Selection Data Model)

### 6.1 หน่วยของการเลือก = `tableName`

```js
state = {
  selectedYears:   Set<number>,     // เช่น {2569, 2570}
  selectedReports: Set<string>,     // เช่น {"s_colon_screen_w", "s_epidem"}
  selectedMainCategory: string|null, // ใช้เพื่อ navigation เท่านั้น ไม่ใช่ selection
  selectedSubCategory:  string|null  // ใช้เพื่อ navigation เท่านั้น
}
```

**Decision:** เก็บ selection เป็น `Set<tableName>` ไม่ใช่ array และไม่ใช่ `report_id`

### 6.2 เหตุผล (design rationale)

| ทางเลือก | ข้อดี | ข้อเสีย | สรุป |
|---|---|---|---|
| `Set<tableName>` | dedupe ฟรี, membership O(1), ตรงกับสิ่งที่ API ต้องใช้ | ชื่อตารางต้องไม่ซ้ำกันในทาง语义 | ✅ **เลือก** |
| Array of objects | เก็บ metadata ได้ | ต้อง dedupe เอง, ค้นหาช้า | ❌ |
| `report_id` | อ้างอิง catalog ได้ | 1 report_id ผูกหลายตาราง (206 เคส), บางตารางไม่มี report_id (130 ตาราง CSV-only) | ❌ |
| index ของแถว | ง่าย | เปราะมาก — master table ถูกแก้บ่อย index เลื่อน | ❌ |

### 6.3 ทำไมไม่ใช้ `report_id`

จากข้อมูลจริง: **206 report_id ถูกใช้กับมากกว่าหนึ่งตาราง** เช่น `report_id 37` ชี้ทั้ง `s_stroke_admit_death` และ `s_opd_all`
และตารางจาก CSV-only จำนวน 130 ตารางไม่มี `report_id` เลย
→ ถ้าใช้ `report_id` เป็น key จะดึงผิดตารางหรือดึงไม่ได้

### 6.4 พฤติกรรมเมื่อตารางซ้ำหลายหมวด

เพราะ key คือ `tableName`:
- เลือกในหมวด A → checkbox ของหมวด B ที่มีตารางเดียวกัน **ขึ้นสถานะเลือกด้วย** (คำนวณจาก state ไม่ใช่จาก event)
- `selectedReports.size` **ไม่เพิ่มเป็นสองเท่า** แม้จะถูกเลือกจาก 2 หมวด
- ตัวเลข "N รายงาน" บนการ์ดนับ **จำนวนแถว** จึงอาจมากกว่าจำนวน unique ที่เลือกจริง (เช่นการ์ดบอก 30 แต่เลือกได้ 29 unique) → เป็นข้อจำกัดที่รับไว้ (§13)

---

## 7. อัลกอริทึมฝั่ง UI (Selection)

### 7.1 ลำดับการเริ่มทำงาน (`DOMContentLoaded`)

```
1. โหลด config.json            → ถ้าล้มเหลว = แสดง error และหยุด
2. ตรวจ ?mock=true             → เปิด MockWebSocket
3. initYearSelector()          → สร้าง checkbox ปีจาก config
4. initProvinceDisplay()       → แสดงจังหวัด (อ่านอย่างเดียว)
5. initWebSocket()             → ต่อ WS, reconnect ทุก 3 วิเมื่อหลุด
6. loadMasterTable()           → fetch CSV → parse → group → render
7. selectDefaultYears()        → เลือกปีตาม years.default_selected
8. loadDashboard() + restoreRunningJob()
```

**Invariant:** ห้ามให้ผู้ใช้กด "เริ่มดึง" ก่อนขั้นที่ 6 เสร็จ เพราะ `state.categories` จะว่าง

#### ⚠️ ลำดับหมวดหมู่มาจาก config ไม่ใช่จาก CSV

`renderMainCategories()` วนตาม `config.categories.order` **เท่านั้น**

```js
const categoryOrder = getCategoryOrder();   // = config.categories.order
categoryOrder.forEach(name => { if (state.categories[name]) { /* render */ } });
```

→ **หมวดหมู่หลักที่อยู่ใน master table แต่ไม่อยู่ใน `config.categories.order` จะไม่ถูกแสดงเลย**
ถ้าเพิ่มหมวดใหม่ใน CSV ต้องเพิ่มชื่อลง `config.json` → `categories.order` ด้วย

(ปัจจุบันทั้ง 5 หมวดใน CSV ตรงกับ config ครบ — และ `config.categories.icons` ยังไม่ถูกใช้จริง
เพราะ `getCategoryIcons()` ใน `app.js` คืนค่า hardcoded ทับ)

### 7.2 การ parse CSV

```js
parseCSV(csvText):
  lines = csvText.trim().split('\n')
  for i in 1..lines.length-1:              // ข้าม header
    values = parseCSVLine(line, delimiter)
    if values.length >= 4:
      push { mainCategory: v[0], subCategory: v[1],
             tableName: v[2], reportName: v[3] }
    else:
      skipped++                             // log warning พร้อมเลขบรรทัด
```

**Delimiter** อ่านจาก `config.data_source.master_table.delimiter` (ค่าเริ่มต้น `,`)
**ตัว parse** รองรับเครื่องหมายคำพูดแบบ CSV มาตรฐาน (`"` สลับ inQuotes)

### 7.3 จัดกลุ่ม 3 ชั้น

```js
groupReportsByCategory():
  categories = {}                                  // { main: { sub: [report, ...] } }
  for r in reports:
    categories[r.mainCategory][r.subCategory].push(r)
```

ผลลัพธ์คือ dict 2 ชั้น — ไม่มีชั้นที่ 3 เป็น object เพราะชั้นที่ 3 คือ array ของรายงานตรง ๆ

### 7.4 การเลือกปี

- checkbox เกิดจาก `config.years.available` (ปัจจุบัน 2564–2570)
- ค่าเริ่มต้นจาก `config.years.default_selected` (ปัจจุบัน `[2570]`)
- ปุ่มเสริม: เลือกทั้งหมด / ยกเลิกทั้งหมด / คืนค่าเริ่มต้น
- **การเลือกปีไม่มีผลต่อ checkbox รายงาน** — เป็นอิสระต่อกัน (orthogonal)

### 7.5 Semantics ของ checkbox

checkbox มี 3 ระดับ แต่ **ความจริงอยู่ที่ `state.selectedReports` เท่านั้น** checkbox เป็นแค่ projection:

```
ระดับ 3 (รายงาน)  : checked = selectedReports.has(tableName)
ระดับ 2 (หมวดย่อย) : checked = reports.every(r => selectedReports.has(r.tableName))
ระดับ 1 (หมวดหลัก) : checked = totalRows > 0 && selectedRows === totalRows
```

**Invariant ที่ต้องรักษา:** การเปลี่ยน state ต้องเรียก `updateMainCategoryCheckboxes()` / `updateSubCategoryCheckbox()` / `updateReportsSelectionUI()` ให้สอดคล้อง — ห้ามพึ่งพา browser checkbox state

**ทำไมต้อง `totalRows > 0`:** กันกรณีหมวดว่าง (0 รายงาน) ไม่ให้ขึ้นว่าถูกเลือกทั้งหมด

### 7.6 Select-all / Clear-all — ตารางการ propagate

| ระดับ | ฟังก์ชัน | ผลกระทบต่อ `selectedReports` | อัปเดต UI |
|---|---|---|---|
| ทุกหมวด | `selectAllMainCategories()` | เพิ่มทุก tableName ใน `state.categories` | การ์ดทุกใบ + summary |
| ทุกหมวด | `clearAllMainCategories()` | `clear()` ทั้ง Set | การ์ด + summary + รายงาน |
| หมวดหลัก | `toggleSelectAllMainCategory(main, bool)` | เพิ่ม/ลบทุก tableName ในหมวดนั้น | การ์ดหมวดนั้น + หมวดย่อย + summary |
| หมวดย่อย | `toggleSelectAllSubCategory(main, sub, bool)` | เพิ่ม/ลบทุก tableName ในหมวดย่อย | checkbox หมวดย่อย + summary |
| หมวดย่อย (จากหน้ารายงาน) | `selectAllInCurrentSubCategory()` | เหมือนข้างบน | + `updateReportsSelectionUI()` |
| รายงานเดี่ยว | `toggleReportSelection(name, bool)` | `add`/`delete` 1 รายการ | summary + หมวดย่อย |

**Pseudocode กลาง**

```
toggleSelectAll(main, sub_optional, isChecked):
  for each report in (sub ? categories[main][sub] : allReportsOf(main)):
    isChecked ? selectedReports.add(report.tableName)
              : selectedReports.delete(report.tableName)
  updateSelectionSummary()
  updateDerivedCheckboxes()
```

**ลำดับการประมวลผลไม่สำคัญ** (idempotent): กดเลือกซ้ำ 2 ครั้ง = ผลเท่ากดครั้งเดียว

### 7.7 การค้นหา (view filter — ไม่ใช่ selection)

```js
searchReports():
  query = input.value.toLowerCase().trim()
  for item in DOM .report-item:
    match = item.dataset.tableName.includes(query) || item.dataset.reportName.includes(query)
    item.classList.toggle('hidden', !match)
```

**ข้อจำกัดที่ต้องรู้:** การค้นหาเป็น **DOM filter อย่างเดียว** ไม่แตะ state
→ กด "เลือกทั้งหมดในหมวดย่อย" ขณะค้นหาอยู่ จะเลือก **รายการที่ถูกซ่อนด้วย** ทั้งหมด
(ตัดสินใจแล้วว่าเหมาะกับ use case "ค้นหาเพื่อยืนยันแล้วเลือกทั้งหมวด")

### 7.8 สรุปการเลือก (Summary panel)

แสดง:
- จำนวนปี + รายการปี (เรียงจากน้อยไปมาก)
- จำนวนรายการที่เลือก (`selectedReports.size`)
- tag ของแต่ละ tableName พร้อมปุ่ม `×` ต่อรายการ (`removeSelectedReport`)

### 7.9 Validation ก่อนเริ่มงาน (`startFetching`)

ตรวจ 3 เงื่อนไขตามลำดับ — ล้มเหลวข้อใดก็หยุดทันทีด้วย `alert()`

```
1. selectedYears.size === 0        → "กรุณาเลือกปีงบประมาณอย่างน้อย 1 ปี"
2. selectedReports.size === 0      → "กรุณาเลือกรายงานอย่างน้อย 1 รายการ"
3. ws.readyState === OPEN ?        → ถ้าไม่: "ไม่สามารถเชื่อมต่อกับเซิร์ฟเวอร์ได้"
```

### 7.10 Payload contract (UI → backend)

```json
{
  "command": "start",
  "years":   [2569, 2570],                          // เรียงจากน้อยไปมาก
  "reports": ["s_colon_screen_w", "s_epidem"],      // ชื่อตาราง (ไม่รับประกันลำดับ)
  "province": "51",
  "force":   false
}
```

คำสั่งหยุด:

```json
{ "command": "stop" }
```

**สัญญา (contract) ที่ backend ต้องรับประกัน:**
- รับ `reports` เป็น array ของ tableName ที่อาจมีค่าซ้ำได้ (frontend dedupe แล้ว แต่ backend ต้อง dedupe อีกชั้น)
- รับ `years` ที่อาจไม่เรียงลำดับ (backend ต้อง sort)
- `force = true` → ดึงใหม่ทั้งหมด (ยกเว้น `skip_tables`)

---

## 8. อัลกอริทึมฝั่ง Backend (Execution)

### 8.1 รับคำสั่งและป้องกันงานชนกัน

```
WS message 'start':
  if busyOwner is set and != 'crawl'  → ปฏิเสธ ("กำลังโหลด schema อยู่")
  if isProcessing                     → ปฏิเสธ ("มีงานกำลังทำงานอยู่")
  if years[] ว่าง หรือ reports[] ว่าง → ปฏิเสธ ("ต้องระบุอย่างน้อยอย่างละ 1")
  acquire busy lock ('crawl')
  try: runJob(...)
  finally: release('crawl'), isProcessing = false, cancelToken = false
```

**busy lock** (`utils/busy.ts`) มีเจ้าของได้ทีละราย: `'crawl'` หรือ `'schema'`
เหตุผล: ทั้งสองงานยิง API ต้นทางเดียวกัน ถ้าวิ่งพร้อมกันจะชนrate limit และทำให้งานช้าลงทั้งคู่

### 8.2 Normalize workload

```js
years  = [...options.years].sort((a,b) => a - b)   // น้อย → มาก
tables = [...new Set(options.tables)]              // dedupe, คงลำดับเดิม
totalRequests = tables.length * years.length
```

### 8.3 ลำดับการวน (สำคัญต่อ UX และ performance)

```
for (index, table) of tables:        ← ตารางอยู่ชั้นนอก
    log "--- [i/N] table ---"
    for (year) of years:             ← ปีอยู่ชั้นใน
        if cancel → break ทั้งสองชั้น
        process one work unit
```

**ทำไมตารางอยู่ชั้นนอก:** log และ progress จะอ่านง่าย (เห็นตารางหนึ่งจบครบทุกปี แล้วไปตารางถัดไป)
**ข้อเสียที่รับไว้:** ถ้าหยุดกลางทาง ตารางท้าย ๆ จะยังไม่ได้เริ่มเลย (ไม่ใช่กระจายทำทุกตารางนิดหน่อย)

### 8.4 Decision tree: ควรข้ามหน่วยงานนี้หรือไม่ — `skipReason(table, year, force)`

**นี่คือหัวใจของอัลกอริทึม "เลือกงาน"** — ตรวจตามลำดับ หยุดที่เงื่อนไขแรกที่ตรง

```
┌─ 1. table อยู่ใน config.backend.fetch.skip_tables ?
│      YES → SKIP "อยู่ในรายการ skip_tables"        (force เอาชนะไม่ได้)
│      NO  ↓
├─ 2. ไม่มี state ของ (table, year) ?
│      YES → ทำงาน (ไม่ skip)                       ← ครั้งแรกของคู่นี้
│      NO  ↓
├─ 3. state.status === 'dirty' ?
│      YES → ทำงาน (ไม่ skip)                       ← มี write ค้างจากรอบก่อน
│      NO  ↓
├─ 4. force === true ?
│      YES → ทำงาน (ไม่ skip)                       ← ผู้ใช้สั่งบังคับ
│      NO  ↓
├─ 5. state.status === 'not_found' ?
│      YES → SKIP "ต้นทางไม่มีตารางนี้ (404/400) — ข้ามถาวร"
│      NO  ↓
├─ 6. year < frozen_before_year   และ status ∈ {ok, empty, filtered_out} ?
│      YES → SKIP "ปีนี้เป็นข้อมูลนิ่งแล้ว (ดึงสำเร็จล่าสุด …)"
│      NO  ↓
├─ 7. year >= frozen_before_year  และ status ∈ {ok, empty, filtered_out}
│      และมี lastOkAt และอายุ < refresh_after_hours ?
│      YES → SKIP "ดึงล่าสุด X ชม. ที่แล้ว (รอบรีเฟรช 24 ชม.)"
│      NO  ↓
└─ 8. ทำงาน (ไม่ skip)
```

**ตารางสรุป**

| สถานะ state | ปี frozen | ปีปัจจุบัน | force=true |
|---|---|---|---|
| ไม่มี state | ดึง | ดึง | ดึง |
| `ok` | **ข้าม** | ข้ามถ้า < 24 ชม. | ดึง |
| `empty` | **ข้าม** | ข้ามถ้า < 24 ชม. | ดึง |
| `filtered_out` | **ข้าม** | ข้ามถ้า < 24 ชม. | ดึง |
| `not_found` | **ข้ามถาวร** | **ข้ามถาวร** | ดึง |
| `error` | ดึง (ลองใหม่) | ดึง (ลองใหม่) | ดึง |
| `dirty` | ดึง | ดึง | ดึง |
| อยู่ใน `skip_tables` | ข้าม | ข้าม | **ข้าม** |

**จุดที่ทีม dev มักเข้าใจผิด:**
1. `skip_tables` **ไม่ถูก override ด้วย `--force`** — ต้องแก้ config เท่านั้น
2. `not_found` ถูก override ด้วย `force` ได้ (บางกรณีต้นทางเพิ่มตารางภายหลัง)
3. `error` **ไม่มี backoff** — รอบถัดไปจะลองใหม่ทันที (ยอมรับได้เพราะรอบปกติห่างกัน ≥ 24 ชม.)
4. `empty` ถือเป็น "สำเร็จ" — ปี frozen ที่ empty จะไม่ถูกตรวจซ้ำอีก

### 8.5 State machine ต่อหนึ่งหน่วยงาน — `processOne()`

```
        ┌──────────────┐
        │ skipReason() │
        └──────┬───────┘
       skip?   │   ไม่ skip
        ┌──────▼──────────────────────────────┐
        │ fetchReportData(table, year, prov)  │
        └──────┬──────────────────────────────┘
               │
   ┌───────────┼────────────────┬─────────────────────┐
   │           │                │                     │
 not_found   error          rows = []             rows > 0
   │           │                │                     │
markNotFound markError      markEmpty          hash + filterSig
   │           │                │                     │
   ▼           ▼                ▼         ┌───────────┴────────────┐
 SKIP        FAIL             EMPTY       │ hash เดิม + DB ตรงจำนวน │
   ถาวร      (ลองใหม่)         (สำเร็จ)     │        YES              │
                                          │  markOk → UNCHANGED     │
                                          │        NO               │
                                          │  markDirty              │
                                          │  saveData()             │
                                          └───────────┬─────────────┘
                                                      │
                                     ┌────────────────┼────────────────┐
                                     │                │                │
                              allFilteredOut    !verified          verified
                                     │                │                │
                            markFilteredOut     markError          markOk
                                     │                │           ensureYearIndex
                                FILTERED_OUT       FAIL           [snapshot]
                                                                   SAVED
```

**Pseudocode**

```
processOne(table, year, province, force):
  reason = skipReason(table, year, force)
  if reason: return SKIPPED(reason)

  result = fetchReportData(table, year, province)
  if !result.ok:
     if result.reason == 'not_found': markNotFound(...); return NOT_FOUND
     markError(...); return FAILED

  if result.rows.length == 0: markEmpty(...); return EMPTY

  filterSig = getFilterSignature()
  hash      = hashRows(result.rows, filterSig)
  prev      = getState(table, year)

  if prev && prev.hash == hash && prev.filterSig == filterSig
     && prev.status in {ok, filtered_out}:
        dbCount = countRowsForYear(table, year)
        if dbCount == prev.rows:
            markOk(...); return UNCHANGED        // ← ประหยัด 1 รอบเขียน
        log warning "hash ตรงแต่จำนวนใน DB ไม่ตรง — เขียนใหม่เพื่อซ่อม"

  markDirty(table, year)                          // ← crash marker
  saved = saveData(table, result.rows, year)      // write-then-cleanup

  if saved.allFilteredOut: markFilteredOut(...); return FILTERED_OUT
  if !saved.verified:      markError(...);      return FAILED
  markOk(...); ensureYearIndex(table)
  if snapshot_enabled: recordSnapshot(table, year, saved.saved, hash)
  return SAVED
```

### 8.6 ทำไมต้องมี `markDirty` ก่อนเขียน

ถ้าโปรเซสตายระหว่าง `saveData` — `_crawl_state` จะยังเป็น `dirty`
รอบถัดไป `skipReason` ข้อ 3 จะคืน `null` (ไม่ skip) → ซ่อมตัวเองอัตโนมัติ

ถ้าไม่มี marker นี้: state อาจเป็น `ok` จากรอบก่อน → รอบใหม่ข้าม → ข้อมูลที่เขียนค้างครึ่ง ๆ กลาง ๆ จะค้างตลอดไป

### 8.7 Change detection: hash + filter signature

```
filterSig = sha1( "1|" + sorted(hospcodes).join(",") ).slice(0,12)   // หรือ sha1("0|(off)")
rowHash   = sha1( stableStringify(record ลบฟิลด์ที่ขึ้นต้นด้วย _) )
hash      = sha1( sorted(rowHash).join("|") + "#" + filterSig )
```

- `hashRecord` เรียง key ก่อน hash → ลำดับ key ไม่ทำให้ hash เปลี่ยน
- `hashRows` เรียง hash ของแต่ละแถวก่อนรวม → **ลำดับแถวไม่กระทบผล** (สำคัญ เพราะ API อาจสลับลำดับ)
- ฟิลด์ที่ขึ้นต้นด้วย `_` (`_id`, `_refreshed_at`, `_batch_id`) ถูกตัดออกก่อน hash
- `filterSig` ถูกผสมเข้า hash → **เปลี่ยน filter = ถือว่าข้อมูลเปลี่ยน** ต้องบันทึกใหม่

**ทำไม hash อย่างเดียวไม่พอ:** hash ตรงแต่จำนวนแถวใน DB ไม่ตรง = มีขยะค้างหรือข้อมูลถูกแก้จากภายนอก
จึงต้องตรวจ `countRowsForYear` เป็นด่านที่สอง ก่อนตัดสินใจ "ไม่ต้องเขียน"

### 8.8 อัลกอริทึมบันทึกข้อมูล — write-then-cleanup

```
saveData(table, rows, year):
  1. filtered = filterByHospcode(rows)                 // เหลือเฉพาะ 15 รหัส
     if filtered.length == 0 → allFilteredOut = true, ไม่แตะ DB เลย

  2. unique = dedupe(rows โดย hashRecord)               // ตัดแถวซ้ำเป๊ะ

  3. batchId = new ObjectId()
     insertMany(unique + {_refreshed_at, _batch_id: batchId})

  4. written = countDocuments({_batch_id: batchId})
     if written != unique.length → deleteMany(batch), throw   // ข้อมูลเดิมยังอยู่

  5. deleteMany({ year ∈ {year, Number(year)} หรือ b_year ∈ {…},
                  _batch_id != batchId })

  6. final = countDocuments(yearFilter(year))
     verified = (final === written)
```

**ทำไมต้อง "เขียนก่อน ลบทีหลัง":** ถ้าตายระหว่างขั้น 3–5 ข้อมูลจะ *ซ้ำ* (แก้ได้ด้วยรันซ้ำ)
ไม่ใช่ *หาย* (แก้ไม่ได้ถ้าต้นทางปิดไปแล้ว)

**`yearFilter` รองรับทั้ง string และ number** เพราะบางตารางต้นทางส่ง `b_year` เป็น number
ถ้าใช้ string อย่างเดียว → `deleteMany` ไม่ลบอะไรเลย → ข้อมูลซ้ำสะสมทุกครั้งที่รีเฟรช

### 8.9 Outcome ทั้ง 7 แบบ

| Outcome | ความหมาย | ผลต่อ state | นับใน counter |
|---|---|---|---|
| `saved` | เขียนข้อมูลใหม่สำเร็จ + ตรวจแล้ว | `ok` | `saved` |
| `unchanged` | hash ตรงและ DB ตรง → ไม่เขียน | `ok` (รีเฟรช lastOkAt) | `unchanged` |
| `empty` | ต้นทางไม่มีข้อมูลปีนี้ | `empty` | `empty` |
| `filtered_out` | ต้นทางมีข้อมูล แต่ไม่มี hospcode ที่ตรง | `filtered_out` | `filteredOut` |
| `skipped` | ถูกข้ามตาม decision tree | **ไม่เปลี่ยน** | `skipped` |
| `not_found` | ต้นทางตอบ 404/400 | `not_found` | `notFound` |
| `failed` | error/timeout/ตรวจไม่ผ่าน | `error` | `failed` |

---

## 9. Rate limiting / Retry / Pagination

### 9.1 Global rate gate (`utils/rate-limiter.ts`)

```js
waitForSlot(minIntervalMs):
  chain = chain.then(async () => {
     wait = lastRequestAt + minIntervalMs - Date.now()
     if (wait > 0) sleep(wait)
     lastRequestAt = Date.now()
  })
  return chain
```

- เป็น **คิว FIFO ระดับโปรเซส** — ทุก caller (job, pagination, schema loader) ใช้คิวเดียวกัน
- ค่า `min_interval_ms` = 20,000 ms (config) → ~3 request/นาที (ปลอดภัยกว่าเพดานต้นทาง ~5/นาที)
- **ห้ามเรียก API ตรงโดยไม่ผ่าน `waitForSlot`** (ยกเว้น schema loader ที่มี interval ของตัวเอง — แต่ถูกกันด้วย busy lock)

### 9.2 Retry strategy

| สถานการณ์ | การกระทำ |
|---|---|
| HTTP 429 | รอตาม `retry-after-strict` / `retry-after` (ถ้าไม่มี = `min_interval × (attempt+1)`), ลองใหม่จนครบ `max_retries` (3) |
| HTTP 404 / 400 | **ไม่ retry** — คืน `not_found` ทันที |
| HTTP 5xx / อื่น ๆ | รอ `min_interval × (attempt+1)` แล้วลองใหม่ |
| Timeout (AbortController) | เหมือน 5xx — รอแล้วลองใหม่ |
| Network error | เหมือน 5xx |

### 9.3 Pagination

```
requestBody = { tableName, year, province, type: 'json' }
page 1: POST /report_data (ไม่มี limit/offset)
        response = array ตรง ๆ หรือ { data:[...], total }
page N: POST /report_data { …, limit: page_size(1000), offset: rows.length }
        ทำจนกว่า rows.length >= total หรือ pages >= max_pages(20)
```

**เพดานจริง:** 20 หน้า × 1,000 แถว = **20,000 แถว/หน่วยงาน**
ถ้าเกิน → log เตือน `ได้ X/Y แถว (ครบเพดาน 20 หน้า)` และยังถือว่า ok (ข้อมูลไม่ครบ!)

---

## 10. อัลกอริทึมความคืบหน้า (Progress)

### 10.1 ตัวนับ

```
total = tables.length × years.length          // นับเป็น "หน่วยงาน"
buckets = { [mainCategory]: { total, done } } // จัดกลุ่มตามหมวดหมู่หลักของตาราง
```

**การ map ตาราง → หมวดหมู่:** ใช้ "หมวดแรกที่พบ" จาก master table (`getTableCategoryMap`)
→ ตารางที่ซ้ำหลายหมวด (5 ตัว) จะถูกนับในหมวดแรกเท่านั้น **ไม่นับซ้ำ**

⚠️ **cache ตลอดอายุโปรเซส** (`categoryMapCache`) — แก้ master table จากหน้า admin แล้ว **ต้อง restart** progress จึงจะจัดหมวดใหม่ถูก

### 10.2 การอัปเดต

```js
bump(table, year):
  buckets[catOf(table)].done++
  overall.done++
  last = { table, year, mainCategory }
  emit progress event (WS) + setLiveJobProgress()
```

`bump` ถูกเรียก **ทุกหน่วยงานที่ประมวลผลจบ** ไม่ว่าจะ saved/skipped/failed
→ progress bar จะเดินถึง 100% เสมอเมื่อจบงาน (แม้มี error)

### 10.3 การประมาณเวลา

```
estMinutes = round(totalRequests × min_interval_ms / 60000)
```
แสดงตอนเริ่มงาน: `แผนงาน: 1058 ตาราง × 1 ปี = 1058 request × 20 วิ ≈ 5 ชม. 53 นาที`

**ไม่รวม** เวลา retry / pagination / DB write → เวลาจริงมักมากกว่าที่ประมาณ 5–15%

---

## 11. Resume หลัง refresh หน้าเว็บ

```
server: liveState = { running, startedAt, years, tableCount, force, progress }
        GET /api/crawl-status → { isProcessing, busy, live, schema }

client: restoreRunningJob()
  ถ้า data.live.running == true:
     - แสดง progress ที่ค้างไว้ทันที
     - เริ่ม poll /api/crawl-status ทุก 5 วิ (สำรองเผื่อ WS หลุด)
     - เมื่อ isProcessing == false → หยุด poll + loadDashboard()
```

**ข้อจำกัด:** กู้ได้แค่ **ความคืบหน้า** ไม่กู้ **รายการที่เลือกไว้** (`selectedReports` หายเมื่อ refresh)

---

## 12. State / Collections ที่ใช้

### 12.1 `_crawl_state` — สถานะต่อ (table, year)

```
_id           : "s_colon_screen_w__2569"     ← `${tableName}__${year}`
tableName     : "s_colon_screen_w"
year          : "2569"                        ← เก็บเป็น string เสมอ
status        : ok | empty | filtered_out | not_found | error | dirty
attempts      : number                        ← ++ เมื่อ error/not_found
lastAttemptAt : Date
lastOkAt      : Date | undefined
rows          : number                        ← จำนวนแถวที่บันทึกสำเร็จ
hash          : string                        ← hash ของชุดข้อมูล
filterSig     : string                        ← sha1 ของ filter ที่ใช้ตอนนั้น
error         : string | undefined
```

### 12.2 `_sync_runs` — ประวัติรอบ

```
_id         : ISO timestamp
startedAt   : Date
finishedAt  : Date | null
years       : number[]
tableCount  : number
force       : boolean
status      : "complete" | "cancelled"
counters    : { saved, unchanged, empty, filteredOut, skipped, notFound, failed, rows }
```

### 12.3 Collection ข้อมูล (`<tableName>`)

```
{ ...row, _refreshed_at: Date, _batch_id: string }
index: { b_year: 1 }, { year: 1 }, { _batch_id: 1 }
```

---

## 13. Edge cases และข้อจำกัดที่รู้อยู่

| # | กรณี | พฤติกรรมปัจจุบัน | ระดับ |
|---|---|---|---|
| 1 | ตารางซ้ำหลายหมวด → การ์ดนับ "N รายงาน" มากกว่าจำนวน unique | นับตามแถว; selection ยังถูกต้อง | ต่ำ (cosmetic) |
| 2 | ค้นหาแล้วกด "เลือกทั้งหมด" จะเลือกของที่ซ่อนอยู่ด้วย | ตั้งใจ — เป็น view filter เท่านั้น | ต่ำ |
| 3 | `tableName` มีเครื่องหมายคำพูด → `onchange="toggleReportSelection('...')"` พัง | ไม่มีในข้อมูลจริง (ตรวจแล้ว 0 ตาราง) | ต่ำ |
| 4 | `updateReportsSelectionUI` อ่านชื่อตารางจาก textContent ของ DOM | เปราะถ้ามี whitespace/escape | ต่ำ |
| 5 | แก้ master table แล้ว `categoryMapCache` ยังเก่า | ต้อง restart โปรเซส | กลาง |
| 5b | เพิ่มหมวดหมู่หลักใหม่ใน CSV แต่ไม่เพิ่มใน `config.categories.order` | หมวดนั้น**ไม่แสดงบน UI** | กลาง |
| 6 | `selectedReports` หายเมื่อ refresh | กู้ได้แค่ progress | กลาง |
| 7 | backend ไม่ตรวจว่า `tableName` มีอยู่จริงใน master table | ยิงอะไรก็ได้ → ได้ `not_found` | ต่ำ (WS อยู่หลัง auth ภายใน) |
| 8 | `skip_tables` เอาชนะ `force` ไม่ได้ | ตั้งใจ (กันการยิงตารางที่รู้ว่า 404) | — |
| 9 | ข้อมูลเกิน 20,000 แถว/หน่วยงาน จะถูกตัด | log เตือน แต่ยัง mark `ok` | **กลาง — ควรแก้** |
| 10 | `error` ไม่มี exponential backoff | รอบถัดไปลองใหม่ทันที | ต่ำ |
| 11 | ปีที่ config ไม่มี แต่ส่งมาทาง WS ก็ยังดึง | backend ไม่ validate กับ `years.available` | ต่ำ |
| 12 | งานถูกยกเลิกกลางทาง → `_sync_runs.status = cancelled` แต่ state ของหน่วยที่ยังไม่เริ่มยังเป็นของเก่า | ถูกต้อง (ไม่มีการแตะ) | — |

### ข้อเสนอปรับปรุง (ไม่เร่งด่วน)
- **#9:** เปลี่ยนจาก `markOk` เป็น `markError` เมื่อ `rows.length < total` และแตะเพดานหน้า — ปัจจุบันทำให้ข้อมูลไม่ครบแต่ระบบคิดว่าครบ
- **#6:** เก็บ `selectedReports` ลง `localStorage` (มี pattern อยู่แล้วใน `admin.js` → `saveDraft`)
- **#5:** ใส่ TTL ให้ `categoryMapCache` (เช่น 60 วิ) หรืออ่าน mtime ของ CSV
- **#5b:** เติมหมวดที่ขาดใน `categories.order` อัตโนมัติ (หรือ fallback ไปใช้ `Object.keys(state.categories)` เมื่อ order ไม่ครบ)

---

## 14. Acceptance Criteria

### AC-1 เลือกทั้งหมดในหมวดหลัก
```
Given  หมวด "ข้อมูลทั่วไป" มี 19 แถว / 18 ตารางไม่ซ้ำ
When   ผู้ใช้กด checkbox ของหมวดนั้น
Then   selectedReports มี 18 รายการ
And    checkbox หมวดย่อยทุกอันในหมวดนั้นขึ้น checked
And    summary แสดง "18 รายการ"
```

### AC-2 ตารางซ้ำหลายหมวด
```
Given  s_mental_group อยู่ใน "ข้อมูลตอบสนอง Service Plan" และ "การเข้าถึงบริการ"
When   ผู้ใช้เลือก s_mental_group จากหมวดแรก
Then   ไปเปิดหมวดที่สอง checkbox ของ s_mental_group ต้อง checked
And    selectedReports.size เพิ่มขึ้นเพียง 1
```

### AC-3 ยกเลิกทั้งหมด
```
When   ผู้ใช้กด "ยกเลิกทั้งหมด"
Then   selectedReports.size === 0
And    checkbox ทุกระดับ unchecked
And   "เริ่มดึง" ต้องฟ้อง "กรุณาเลือกรายงานอย่างน้อย 1 รายการ"
```

### AC-4 skip_tables ชนะ force
```
Given  s_bst1 อยู่ใน config.backend.fetch.skip_tables
When   รัน crawl ด้วย --force
Then   s_bst1 ไม่ถูกยิง request
And    counter.skipped เพิ่มขึ้นตามจำนวนปีที่เลือก
```

### AC-5 frozen year ไม่ดึงซ้ำ
```
Given  frozen_before_year = 2570 และ state ของ (s_epidem, 2569) เป็น ok
When   รัน crawl ปี 2569 โดยไม่ใส่ --force
Then   หน่วยงานนี้ถูก skip ด้วยเหตุผล "ปีนี้เป็นข้อมูลนิ่งแล้ว"
And    ไม่มี request ไปยัง API
```

### AC-6 ปีปัจจุบันรีเฟรชตามรอบ
```
Given  refresh_after_hours = 24, lastOkAt = 2 ชั่วโมงก่อน
When   รัน crawl ปี 2570
Then   ถูก skip "ดึงล่าสุด 2.0 ชม. ที่แล้ว"
When   lastOkAt = 25 ชั่วโมงก่อน
Then   ถูกดึงใหม่ (saved หรือ unchanged)
```

### AC-7 ข้อมูลไม่เปลี่ยน → ไม่เขียน DB
```
Given  hash และ filterSig ตรงกับ state เดิม และจำนวนแถวใน DB ตรงกับ state.rows
When   ประมวลผลหน่วยงานนั้น
Then   outcome = unchanged
And    ไม่มี insert/delete ใด ๆ ใน collection
```

### AC-8 filter เปลี่ยน → เขียนใหม่
```
Given  เปลี่ยน config.filter.hospcodes (เพิ่ม 1 รหัส)
When   ประมวลผลตารางเดิมที่ hash ข้อมูลเท่าเดิม
Then   filterSig เปลี่ยน → hash เปลี่ยน → outcome = saved
```

### AC-9 ต้นทางว่างข้อมูล
```
When   API คืน []
Then   state.status = 'empty'
And    outcome = empty
And    ข้อมูลเดิมใน DB (ถ้ามี) ไม่ถูกลบ
```

### AC-10 filter ตัดออกทั้งหมด
```
Given  ต้นทางมีข้อมูล แต่ไม่มี hospcode ในลิสต์ 15 รหัส
Then   state.status = 'filtered_out'
And    ไม่มีการ insert/delete
And    log แสดง "ไม่แตะข้อมูลเดิม"
```

### AC-11 โปรเซสตายระหว่างเขียน
```
Given  markDirty ถูกเรียกแล้ว แต่โปรเซสตายก่อนจบ saveData
When   รันใหม่
Then   skipReason คืน null (ไม่ข้าม)
And    ข้อมูลถูกเขียนใหม่ทั้งชุด (write-then-cleanup ลบของเดิม)
```

### AC-12 ตรวจหลังเขียนไม่ผ่าน
```
Given  insert สำเร็จ แต่ countDocuments(yearFilter) != written
Then   state.status = 'error'
And    outcome = failed
And    ห้าม markOk
```

### AC-13 progress ครบ 100%
```
Given  เลือก 10 ตาราง × 2 ปี = 20 หน่วยงาน
When   งานจบ (มีทั้ง saved, empty, failed ปนกัน)
Then   progress.overall.done === 20
And    progress.overall.total === 20
```

### AC-14 กันงานชนกัน
```
Given  มี crawl กำลังทำงาน
When   ผู้ใช้กดเริ่ม crawl อีกครั้ง
Then   ได้ข้อความ "มีงานกำลังทำงานอยู่" และไม่เริ่มงานใหม่
When   ผู้ใช้เริ่มโหลด schema
Then   ได้ข้อความแจ้งว่าต้องรอ crawl เสร็จ
```

---

## 15. ภาคผนวก — ตัวเลขจริงของระบบ (2026-11-27)

```
master table          : 1,101 แถว / 1,058 ตาราง / 5 หมวดหลัก / 51 คู่ (หมวดหลัก, หมวดย่อย)
แถวส่วนเกิน            : 43 แถว (1,101 − 1,058) มาจาก 32 ตารางที่มีหลายแถว
                        ในจำนวนนี้ 5 ตารางอยู่ต่างหมวดหลัก (ที่เหลือซ้ำในหมวดเดียวกัน)
skip_tables           : 44 ตาราง (ต้นทางตอบ 404/400)
filter.hospcodes      : 15 รหัส (ขอบเขต = 15 หน่วยของลำพูน ไม่ใช่ทั้งจังหวัด)
min_interval_ms       : 20,000 (≈3 request/นาที)
max_retries           : 3
frozen_before_year    : 2570 (2564–2569 = นิ่ง)
refresh_after_hours   : 24
page_size / max_pages : 1,000 / 20 → เพดาน 20,000 แถว/หน่วยงาน
ปีที่เปิดใช้งาน        : 2564–2570 (default 2570)

จำนวนตารางไม่ซ้ำต่อหมวดหลัก:
  ข้อมูลตอบสนอง Service Plan  392 แถว → 379 ตาราง
  ส่งเสริมป้องกัน              271 แถว → 267 ตาราง
  การเข้าถึงบริการ              253 แถว → 242 ตาราง
  สถานะสุขภาพ                  166 แถว → 157 ตาราง
  ข้อมูลทั่วไป                  19 แถว →  18 ตาราง

ตัวอย่างขนาดงาน:
  1 ตาราง × 1 ปี        = 1 request   ≈ 20 วิ
  1,058 ตาราง × 1 ปี     = 1,058 req   ≈ 5 ชม. 53 นาที
  15 ตาราง × 3 ปี        = 45 req      ≈ 15 นาที
```

---

## 16. Reference — ไฟล์และฟังก์ชันที่เกี่ยวข้อง

| ไฟล์ | หน้าที่ |
|---|---|
| `frontend/js/app.js` | selection ทั้งหมด (§7): `parseCSV`, `groupReportsByCategory`, `renderMainCategories`, `toggleSelectAllMainCategory`, `toggleSelectAllSubCategory`, `toggleReportSelection`, `startFetching` |
| `frontend/index.html` | โครง UI 3 ชั้น + summary + log panel |
| `backend/src/index.ts` | WS handler, validate, busy lock, `executeJob` |
| `backend/src/services/job.service.ts` | `runJob`, `skipReason`, `processOne`, progress tracker, live state |
| `backend/src/services/api.service.ts` | `fetchReportData` — retry/429/pagination |
| `backend/src/services/db.service.ts` | `filterByHospcode`, `yearFilter`, `saveData`, `countRowsForYear`, `ensureYearIndex` |
| `backend/src/services/state.service.ts` | `_crawl_state` CRUD, `_sync_runs`, `getStatusCounts` |
| `backend/src/services/settings.service.ts` | `getFetchConfig`, `getFilterSignature`, `isTableSkipped` |
| `backend/src/utils/rate-limiter.ts` | global FIFO rate gate |
| `backend/src/utils/hash.ts` | `hashRecord`, `hashRows` |
| `backend/src/utils/csv.reader.ts` | อ่าน master table ฝั่ง server (7 คอลัมน์) |
| `backend/src/cli/crawl.ts` | runner สำหรับ cron/Task Scheduler |
| `config.json` | ค่าทั้งหมดที่อัลกอริทึมอ่าน (§5–§9) |
| `backend/opendata_master_table.csv` | แหล่งรายการรายงาน |

---

*เอกสารนี้สะท้อนโค้ด ณ commit `f5ad500` — หากแก้ไขอัลกอริทึมใน §7–§10 ต้องอัปเดตเอกสารพร้อมกัน*
