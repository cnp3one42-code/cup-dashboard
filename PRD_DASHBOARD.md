# PRD — ระบบแดชบอร์ดข้อมูลสุขภาพ CUP ลี้

> **เวอร์ชัน:** 0.3.1 (ปรับตามผลรีวิว v0.2 + ยืนยันข้อมูล deployment 2026-11-27)
> **วันที่:** 2026-11-27
> **สถานะ:** ยังไม่เริ่มเขียนโค้ด — รออนุมัติเข้า M0
> **URL เป้าหมาย:** `https://erp-leehospital.moph.go.th/cupli-dashboard/` (sub-path ของ ERP)
> **เจ้าของระบบ:** ทีมพัฒนา CUP ลี้
> **เอกสารที่เกี่ยวข้อง:** `DASHBOARD_CONCEPT.md`, `SCHEMA_REFERENCE.md`, `PRD.md` (ระบบ fetcher), `opendata_master_table_version2.csv`, `h_office_cup_li.csv`

**ลำดับความสำคัญของเอกสาร (เมื่อขัดกัน):** `PRD_DASHBOARD.md` (ไฟล์นี้) → `DASHBOARD_CONCEPT.md` → `PRD.md` ของ fetcher

### สรุปการเปลี่ยนแปลง v0.2 → v0.3 (ตามผลรีวิว)
| ประเด็น | เดิม (v0.2) | ใหม่ (v0.3) |
|---|---|---|
| Deployment | Windows Server + NSSM/Task Scheduler | **Docker (multi-stage) + compose บน Debian 13 (Trixie)** |
| Network | `localhost:27017` | **External Docker network + ชื่อ container ของ MongoDB** (ไม่ expose 27017) |
| Config/schema | 1 ไฟล์/รายงาน (1,000+ ไฟล์) + poll ทุก 2 วิ | **ไฟล์ตามหมวดหลัก (5 ไฟล์) + DB mirror + reload on-demand** |
| Query | ดึงแถวดิบมาคำนวณใน Python | **MongoDB Aggregation Pipeline** (`$match`/`$group`/`$sum`) แล้วคำนวณสูตรใน Python |
| Index | ไม่ระบุ | **M0 ประเมิน/แนะนำ compound index `{b_year, hospcode}`** (ฝ่ายข้อมูลเป็นผู้สร้าง) |
| KPI | ไม่มี Gap | **เพิ่ม Gap to Target (จำนวนที่ต้องทำเพิ่ม/ลด)** |
| API | path กว้าง ๆ | **ระบุ Request/Response contract ครบ** |
| Path | ไม่ระบุ | **รองรับ sub-path `/cupli-dashboard`** (Vite base, router, API prefix, cookie path) |

---

## 1. บทนำ

### 1.1 ชื่อระบบ
**แดชบอร์ดข้อมูลสุขภาพ CUP ลี้** (โปรเจกต์ `cup-dashboard`)
ให้บริการที่ `https://erp-leehospital.moph.go.th/cupli-dashboard/`

### 1.2 วัตถุประสงค์
ระบบแดชบอร์ดสำหรับ **เรียกดู เปรียบเทียบ และติดตามผลการดำเนินงาน** ของหน่วยบริการในเครือข่าย CUP ลี้ จากข้อมูลที่ระบบ `opendata_moph_fetch` ดึงมาจาก OpenData MOPH และเก็บใน MongoDB โดยแดชบอร์ดเป็น **ผู้บริโภคข้อมูลฝั่งอ่านเท่านั้น (read-only)**

### 1.3 ผู้ใช้เป้าหมาย
| กลุ่ม | สิทธิ์ | ใช้งานหลัก |
|---|---|---|
| ผู้ใช้ทั่วไป (viewer) | ดู/กรอง/export | ดูภาพรวม เปรียบเทียบหน่วย ตรวจสอบตัวเลข |
| ผู้ดูแลระบบ (admin) | ทุกสิทธิ์ของ viewer + จัดการ schema/KPI + ดู audit | ตั้งค่า KPI ของรายงาน, แก้ไข schema, ตรวจสอบประวัติแก้ไข |

### 1.4 ความสัมพันธ์กับระบบเดิม
| ระบบ | หน้าที่ | ขอบเขตแดชบอร์ด |
|---|---|---|
| `opendata_moph_fetch` (fetcher) | ดึง/กรอง/เขียน MongoDB, มี admin UI สำหรับสั่ง crawl | **อ่านอย่างเดียว** · ไม่แก้โค้ด/`config.json`/`filter` |
| แดชบอร์ด (โปรเจกต์นี้) | อ่าน MongoDB → คำนวณ KPI → แสดงผล | แยกโปรเจกต์ใหม่ ไม่ผูกกับ batch/CLI ของ fetcher |

> `frontend/index.html` และ `frontend/admin.html` ของ fetcher เป็น **เครื่องมือสั่ง crawl** ไม่ใช่แดชบอร์ดข้อมูล — คนละหน้าที่กัน

### 1.5 ขอบเขต v1
- เมนู/ตัวกรองครบ 3 ระดับ: **หมวดหมู่หลัก → หมวดหมู่ย่อย → ชื่อรายงาน (ไทย)** แบบ multi-select (All OR Many, เลือกย่อยได้ตามใจ)
- ตัวกรอง **hospcode** จาก `h_office_cup_li` (15 หน่วย) แบบ multi-select
- แสดง **Overall (15 หน่วย)** คู่กับที่เลือกเสมอ
- คำนวณ KPI ตาม schema ที่ admin กำหนด (formula + หน่วย + ทิศทาง + เป้าหมาย + Gap to Target)
- เปรียบเทียบ: ระหว่างหน่วย / ระหว่างรายงาน / ระหว่างหมวดหมู่ (ร้อยละ)
- Admin: เพิ่ม/แก้/ลบ schema และ KPI ผ่าน GUI หรือ JSON (import/ไฟล์) — **ทุกการแก้ไขต้องถูก log**
- Auth แยก viewer / admin
- Export ข้อมูลที่กำลังดู (CSV UTF-8 BOM; xlsx พิจารณาเฟสถัดไป)
- Deploy เป็น container และให้บริการใต้ sub-path `/cupli-dashboard`

### 1.6 สิ่งที่ไม่ทำใน v1
- ไม่เขียน/แก้/ลบข้อมูลใน collection ต้นทาง (เขียนได้เฉพาะ audit/mirror ใน `dashboard_meta`)
- ไม่ดึงข้อมูลจาก OpenData API เอง (เป็นหน้าที่ fetcher/แพลตฟอร์มข้อมูล)
- ไม่ทำ user management หลายคน/role ละเอียด (v1 ใช้รหัสผ่านร่วม 2 ชุด: viewer/admin)
- ไม่คำนวณหรือเปรียบเทียบกับรายงานระดับจังหวัดของ HDC
- ไม่แสดงรายงานที่ยังไม่มี schema ในมุมเปรียบเทียบ (แสดงในเมนูแบบ disabled + หน้า coverage ของ admin)

---

## 2. ข้อมูลต้นทาง

### 2.1 แหล่งข้อมูล
| แหล่ง | รายละเอียด |
|---|---|
| MongoDB `data_cup_li` | 1 ตาราง = 1 collection · metadata แถว: `_id`, `_refreshed_at`, `_batch_id` · ฟิลด์ตาม schema ต้นทาง + `b_year` (string) |
| MongoDB `dashboard_meta` | เก็บ audit + schema mirror (เขียนได้เฉพาะฐานนี้) |
| `opendata_master_table_version2.csv` | **แหล่งความจริงของเมนู** — คอลัมน์: `หมวดหมู่หลัก`, `หมวดหมู่ย่อย`, `ชื่อรายงาน (English)` (= tableName), `ชื่อรายงาน (ไทย)`, `cat_id`, `report_id`, `main_report_id` |
| `h_office_cup_li.csv` | 15 หน่วยบริการ (`hospcode` + `name`, TAB-delimited) |
| Connection string | จาก `.env` (`MONGO_URI`) — **ห้าม hardcode, ห้าม commit** |

### 2.2 ข้อเท็จจริงที่ตรวจจากไฟล์จริง (2026-11-27)
| รายการ | ค่า |
|---|---|
| แถวใน master table | 1,101 แถว |
| หมวดหมู่หลัก | 5 หมวด |
| หมวดหมู่ย่อย | 51 หมวด (PRD เดิมระบุ 45 — ใช้ค่าจริง 51) |
| tableName ไม่ซ้ำ | 1,058 ตาราง |
| ตารางที่ถูกใช้มากกว่า 1 รายงาน | 32 ตาราง / 43 แถวส่วนเกิน (สูงสุด: `s_epidem` ใช้ 9 รายงาน) |
| `report_id` | ไม่ unique (954 ค่าไม่ซ้ำ) · 131 แถวว่าง |
| `cat_id` | ไม่ unique (52 ค่า) · 4 ค่าใช้ข้ามหมวดย่อย · 131 แถวว่าง |
| แถวที่ขาด `cat_id` + `report_id` + `main_report_id` | 131 แถว (ยังมีชื่อหมวด/ชื่อรายงานครบ) |
| ชื่อรายงาน (main, sub, ไทย) ซ้ำกัน | 19 คู่ |
| ชื่อรายงานที่มีลักษณะเป็น % / อัตรา | 548 จาก 1,101 (49.8%) |
| หน่วยบริการ | 15 หน่วย |

**ข้อสรุปสำคัญ:** ข้อมูลเมนูมีคุณภาพไม่พอที่จะใช้ `report_id`/`cat_id` เป็น key → ระบบต้อง **generate `reportKey` เอง** และเก็บถาวรใน `config/catalog.json`

### 2.3 กติกาความถูกต้องของข้อมูล (ห้ามละเมิด)
1. **ขอบเขต = 15 หน่วยของ CUP ลี้เท่านั้น** ไม่ใช่ทั้งจังหวัด
2. **Overall = 15 หน่วยเท่านั้น** (ไม่ใช่ 49 หน่วยที่ API ส่งมา)
3. **ห้ามนำตัวเลขไปเทียบกับรายงานระดับจังหวัดของ HDC** — แสดง disclaimer ทุกหน้าจอ
4. ปีสาธิตหลัก = **2569** (2570 เป็นปีไม่ครบ — ต้องติดป้าย)
5. `b_year` เก็บเป็น string — query ต้องรองรับทั้ง string/number
6. แถวที่ไม่มีข้อมูลต้องแสดง "—"/"ไม่มีข้อมูล" **ห้ามแทนด้วย 0**
7. ตัวหาร = 0 → KPI เป็น null (แสดง "–") ไม่ใช่ 0
8. หน่วยที่ไม่มีข้อมูลต้องยังปรากฏในรายการ (ไม่ให้หายไปจากขอบเขต)

### 2.4 ตารางต้นแบบสำหรับตรวจรับ
`s_colon_screen_w` — ผลคัดกรองมะเร็งลำไส้ใหญ่ด้วย FIT test (workload), `report_id` 469, หมวด: ข้อมูลตอบสนอง Service Plan > สาขามะเร็ง
- 2569: 12 แถว · FIT บวก **97** · FIT ลบ **499** (รวม 596)
- 2570: 1 แถว (`06094`) — ข้อมูลบางมาก
- หน่วยที่ไม่มีข้อมูล: `06089`, `06090`, `06093`

---

## 3. หลักการออกแบบ

1. **Metadata-driven** — เมนู/ตัววัด/KPI มาจาก config ไม่ใช่โค้ด
2. **Config ปลอดภัยกับ container** — ไฟล์ config ต้องอยู่ใน volume/bind-mount ที่คงอยู่ข้ามการ recreate; runtime อ่านจาก memory; reload on-demand (ไม่ poll)
3. **ห้าม hardcode เด็ดขาด** — ชื่อรายงาน, สูตร KPI, รายชื่อหน่วย, เกณฑ์ตัวเลข, ปี default, ข้อความ label ต้องมาจาก `config/` หรือ `.env`
4. **Overall เป็น baseline ถาวร** — ทุกมุมมองเปรียบเทียบต้องมี Overall ของ 15 หน่วยคู่กันเสมอ
5. **Aggregation-first** — ให้ MongoDB รวมยอด (`$sum`) แล้วส่งเฉพาะยอดเข้าสู่ Python เพื่อคำนวณสูตร
6. **ซื่อสัตย์ต่อข้อมูล** — แสดงความไม่ครบ/ความเก่า/ขนาดตัวอย่างเล็ก อย่างชัดเจน
7. **Sub-path ready** — ทุก path (asset, router, API, cookie) ทำงานใต้ `/cupli-dashboard/` ได้โดยไม่ต้องแก้โค้ด
8. **อ่าน-only ต่อข้อมูลสุขภาพ** — เขียนได้เฉพาะ `dashboard_meta` (audit/mirror)

---

## 4. ความต้องการด้านฟังก์ชัน (Functional Requirements)

### 4.1 เมนูและตัวกรอง

#### FR-D01: เมนู 3 ระดับแบบ multi-select (cascade)
- **คำอธิบาย:** tree `หมวดหมู่หลัก → หมวดหมู่ย่อย → ชื่อรายงาน (ไทย)` จาก `config/catalog.json`
- **กติกาการเลือก:**
  - เลือกโหนดพ่อ = เลือกใบทั้งหมดใต้โหนดนั้น (ปัจจุบัน)
  - เลือก/ยกเลิกใบทีละใบได้ → พ่อแสดงสถานะ indeterminate
  - เลือกหลายหมวดหลัก/หลายหมวดย่อย/หลายรายงานพร้อมกันได้ (union)
  - มีปุ่ม "เลือกทั้งหมด / ล้างทั้งหมด" ทุกระดับ และช่องค้นหาชื่อรายงาน
- **ข้อจำกัด:** จำนวนรายงานต่อการ query 1 ครั้ง ≤ `settings.maxReportsPerQuery` (default 20) — เกินแล้วแจ้งให้แบ่งดู
- **ผลลัพธ์:** ชุด `reportKey` ระดับใบ (leaf)
- **Acceptance:** เลือก 2 หมวดย่อยจาก 1 หมวดหลัก แล้วเลือก 3 รายงานในหมวดแรกและ 1 รายงานในหมวดที่สอง → query เฉพาะ 4 รายงาน และสถานะ checkbox ถูกต้อง

#### FR-D02: ตัวกรอง hospcode
- **คำอธิบาย:** multi-select จาก 15 หน่วย (`config/units.json` generate จาก `h_office_cup_li.csv`)
- **ค่าเริ่มต้น:** ทั้ง 15 หน่วย
- **แสดงผล:** ชื่อหน่วย + รหัส (เช่น `06094 · รพ.สต.บ้านแม่ป๊อก`)
- **Acceptance:** เลือก 3 หน่วย → KPI/กราฟ/ตารางใช้เฉพาะ 3 หน่วย แต่ Overall ยังเป็น 15 หน่วย

#### FR-D03: ตัวกรองปีงบประมาณ
- **คำอธิบาย:** เลือกปีเดียวสำหรับมุมมองหลัก (default จาก `settings.defaultYear` = 2569)
- **ปีที่มีให้เลือก:** จาก config/DB (2564–2570)
- **ตารางที่ไม่มีฟิลด์ปี:** ปิดตัวกรองอัตโนมัติ + ป้าย "ไม่แยกตามปี"
- **Acceptance:** เปลี่ยนปี → ข้อมูลทั้งหมดรีเฟรช; 2570 แสดงป้าย "ปีไม่ครบ (YTD)"

### 4.2 การคำนวณ KPI

#### FR-D04: กติกาการคำนวณ (Pooled + Equal-weight)
ต่อ 1 รายงาน และ 1 หน่วย:
```
n_u = Σ(ค่าฟิลด์ตัวตั้งของหน่วย u)      (ตาม rowFilter ถ้ามี)
d_u = Σ(ค่าฟิลด์ตัวหารของหน่วย u)       (ถ้า schema กำหนด)
```
- **ชุดที่เลือก (S):** `N_S = Σ_{u∈S} n_u` · `D_S = Σ_{u∈S} d_u` → `rate_S = expr(N_S, D_S)`
- **Overall (15 หน่วย):** `N_all = Σ_{u∈all15} n_u` · `D_all = Σ_{u∈all15} d_u` → `rate_all = expr(N_all, D_all)`
- **ส่วนต่าง:** `Δ = rate_S − rate_all` (percentage point ถ้า KPI เป็น %)
- **ระดับหมวดหมู่:** pooled ของแต่ละหมวดที่เลือก แล้ว **เฉลี่ยเท่ากันทุกหมวด (equal weight)**
- **ระดับภาพรวมหลายหมวด:** ค่าเฉลี่ย equal-weight ของค่าระดับหมวด (เฉพาะหมวดที่มีข้อมูล; แสดงจำนวนหมวด)
- **หน่วยที่ไม่มีข้อมูล:** ไม่ถูกนับใน N/D (ไม่ใช่ 0) — แสดง "—"
- **ตัวหาร = 0:** KPI = null → "–"
- **ตัวอย่างเล็ก:** `d < settings.smallSampleThreshold` (default 30) → ⚠ "ตัวอย่างเล็ก"
- **Acceptance:** colon 2569 ทั้ง 15 หน่วย → FIT+ 97, FIT− 499, rate 16.3%; เลือก 3 หน่วยใด ๆ → pooled ตรงกับผลบวกมือ

#### FR-D05: KPI ต่อรายงาน + ทิศทาง + เป้าหมาย + Gap to Target
- 1 รายงานมี KPI ได้หลายตัวตาม `kpis[]` (จำนวน / ร้อยละ / อัตราต่อแสน)
- **ทิศทาง:** `higher_better` / `lower_better` / `neutral` → สี/ลูกศร/ป้ายบรรลุเป้า
- **เป้าหมาย (optional):** `target` ในหน่วยเดียวกับ KPI
- **Gap to Target (ใหม่):** คำนวณจำนวนที่ต้องทำเพิ่ม/ลดเพื่อถึงเป้า
  - KPI เป็น rate และมีตัวหาร: `required_num = ceil(target_fraction × D)` → `gap_cases = required_num − N`
  - KPI เป็น count: `gap = target − N`
  - `direction = lower_better`: `gap = current − target` (ค่าบวก = ต้องลด)
  - แสดงทั้ง `gap_cases` (ราย) และ `gap_pp` (percentage point) เมื่อเป็น %
- **Acceptance:** ตั้ง target 80% ให้ colon → ระบบแสดง "ต้องคัดกรองเพิ่มอีก N ราย (อีก X pp)" และอัปเดตตามตัวกรอง

#### FR-D06: KPI ที่แสดงผลลัพธ์
- ทุก KPI ที่คำนวณต้องมี: `value`, `overall`, `delta`, `n`, `d`, `target`, `gap`, `smallSample`, `hasData`
- **Acceptance:** ค่าทั้งหมดสอดคล้องกับ FR-D04/FR-D05

### 4.3 หน้าจอและมุมมอง

#### FR-D07: หน้าภาพรวม / เปรียบเทียบ (V1 — หน้าแรก)
- **KPI band:** สรุปของชุดที่เลือกเทียบ Overall ต่อรายงาน/หมวด
- **Compact comparison (default เมื่อ > 4 รายงาน):** 1 แถวต่อรายงาน → `Overall | Pooled ของหน่วยที่เลือก | Δ | Gap to Target | จำนวนหน่วยที่มีข้อมูล`
- **Matrix comparison (≤ 4 รายงาน หรือกดสลับ):** แถว = รายงาน, คอลัมน์ = หน่วยที่เลือก + Overall
- **กราฟ:** grouped bar (หน่วยที่เลือก vs Overall) หรือ dot plot + reference line ของ Overall
- **Acceptance:** ตัวเลขทุกจุดตรงกับ FR-D04; มี Overall ทุกกรณี

#### FR-D08: ระดับหมวดหมู่ (Category roll-up)
- ตาราง/กราฟสรุปรายหมวดย่อยและหมวดหลักของชุดที่เลือก เทียบ Overall
- **กติกา:** pooled ภายในหมวด → เฉลี่ย equal-weight ข้ามหมวด
- **Acceptance:** เลือก 3 หมวดย่อย → แสดง 3 ค่า + ค่าเฉลี่ยถ่วงเท่ากัน พร้อม Overall

#### FR-D09: รายละเอียดรายงาน (Drill-down)
- ตารางรายหน่วย (15 แถว ถ้าใช้ hospcode) + Overall
- แนวโน้มตาม `periods` (ไตรมาส/เดือน) — เฉพาะเมื่อ schema กำหนด
- ป้ายสถานะข้อมูล (มีข้อมูล/ไม่มีข้อมูล/ข้อมูลร่วมตาราง)
- **Acceptance:** เปิดจากหน้าภาพรวมได้ และตัวเลขตรงกัน

#### FR-D10: ตารางข้อมูลดิบ (V4)
- แถวจริง + metadata (`_refreshed_at`, `date_com`)
- ค้นหา/เรียง/กรอง + pagination
- ระบุ key ที่ใช้จริง (`hospcode + areacode + b_year`)
- **Acceptance:** จำนวนแถวตรงกับ DB; สอดคล้องกับ KPI

#### FR-D11: Export
- Export มุมมองปัจจุบันเป็น CSV UTF-8 **มี BOM** (ชื่อไฟล์ระบุปี/ตัวกรอง/เวลา)
- xlsx: พิจารณาเฟสถัดไป
- **Acceptance:** เปิด Excel ไทยถูกต้อง; ยอดตรงกับ KPI

### 4.4 ความสดของข้อมูลและสถานะพิเศษ

#### FR-D12: Freshness
- แสดงเวลาข้อมูลล่าสุด (`max(date_com)`/`_refreshed_at`) ต่อรายงาน
- เตือนเมื่อเก่าเกิน `settings.staleDays` (default 7)
- **Acceptance:** จำลองข้อมูลเก่าแล้วขึ้นคำเตือน

#### FR-D13: สถานะ coverage / ข้อมูลไม่พร้อม
| สถานะ | การแสดงผล |
|---|---|
| ยังไม่มี schema | เมนู disabled "ยังไม่ตั้งค่า" + หน้า coverage ของ admin |
| schema มี แต่ collection ไม่มีใน DB | "ยังไม่มีข้อมูล" |
| ตารางใช้ร่วมหลายรายงาน แต่ไม่มีตัวแยกข้อมูล | ป้าย "ข้อมูลร่วมตาราง — ยังแยกไม่ได้" |
| ตารางไม่มี `hospcode` | ปิดตัวกรองหน่วย + ป้าย "ภาพรวมเท่านั้น" |
| ตารางไม่มี `b_year` | ปิดตัวกรองปี + ป้าย "ไม่แยกตามปี" |
| หน่วยไม่มีแถว | "—" ไม่ใช่ 0 |

### 4.5 Admin และ Audit

#### FR-D14: จัดการ schema/KPI
- หน้า admin: รายการ 1,101 รายงาน + สถานะ coverage
- ฟอร์มแก้ไข + ช่อง JSON ดิบ + Validate + Preview
- Import/Export JSON (bundle ทั้งชุด หรือเลือกบางรายงาน)
- การแก้ไขจาก GUI: เขียนไฟล์ใน `config/schemas/` + mirror ลง `dashboard_meta.schemas` + audit
- **Acceptance:** แก้ KPI colon ผ่าน GUI → ค่าเปลี่ยนทันที และมี audit entry

#### FR-D15: แก้ไขด้วยมือ (manual edit) — ปลอดภัยกับ container
- **Canonical source:** ไฟล์ JSON ที่ bind-mount (ดู §6) — **ไฟล์ตามหมวดหลัก 5 ไฟล์** ไม่ใช่ 1,000 ไฟล์
- **Workflow:** แก้ไฟล์ด้วย text editor → เรียก `POST /api/admin/reload` (หรือปุ่มในหน้า admin) → ระบบเทียบ hash → validate → apply → audit
- **ไม่ poll ทุก 2 วินาที**; มี watchdog แบบ event-based เป็นออปชัน (`SCHEMA_WATCH=false` เป็นค่าเริ่มต้น)
- ไฟล์ไม่ถูกต้อง: คงค่า last-good + แจ้ง error + log
- **Fallback:** ถ้า volume ไม่ได้ mount/เขียนไม่ได้ → โหมด read-only + แบนเนอร์เตือน (อ่านจาก DB mirror ถ้ามี)
- **Acceptance:** แก้ไฟล์แล้วกด Reload → ภายใน 1 request แดชบอร์ดใช้ค่าใหม่ + audit entry source=`file`

#### FR-D16: Audit log
- บันทึก: create/update/delete schema, import, reload ที่ตรวจพบการเปลี่ยน, login (สำเร็จ/ล้มเหลว), export
- ฟิลด์: `ts`, `actor` (admin/`file`/`cli`), `source`, `action`, `reportKey`, `file`, `before`, `after`, `diff`, `sha256`
- หน้า admin ดู/กรอง audit
- **Acceptance:** แก้ 3 ครั้ง → 3 entries พร้อม before/after

#### FR-D17: Authentication / Authorization
- รหัสผ่าน 2 ชุดจาก `.env`: `VIEWER_PASSWORD`, `ADMIN_PASSWORD` (แนะนำเก็บเป็น hash)
- Session cookie: httpOnly, SameSite=Lax, `Path=/cupli-dashboard`, อายุตาม config
- `/cupli-dashboard/api/admin/*` ต้องเป็น admin เท่านั้น
- **Acceptance:** viewer เรียก admin API ได้ 403; ไม่ login เข้าหน้าข้อมูลไม่ได้ (เมื่อ `AUTH_ENABLED=true`)

### 4.6 ข้อความและความโปร่งใส

#### FR-D18: Disclaimer & คำอธิบาย
- ทุกหน้าจอ: "ขอบเขต 15 หน่วยของ CUP ลี้ — ไม่ใช่ยอดจังหวัด และไม่สามารถเทียบกับรายงาน HDC ได้"
- หน้า Help อธิบาย pooled / equal-weight / gap
- แสดงสูตร KPI ที่ใช้จริงของรายงานนั้น

---

## 5. กติกาการคำนวณ KPI (เชิงเทคนิค)

### 5.1 การรวมยอด
```
สำหรับแต่ละรายงาน:
  rows_u = rows ที่ hospcode = u, b_year = y, ผ่าน rowFilter
  n_u = sum(rows_u[numerator.fields])
  d_u = sum(rows_u[denominator.fields])          # ถ้ามี

  N_S = Σ n_u (u ∈ selected)      D_S = Σ d_u (u ∈ selected)
  N_all = Σ n_u (u ∈ all 15)      D_all = Σ d_u (u ∈ all 15)

  kpi_value = eval_safe(expr, {num, den, fields, constants})
  delta_pp  = kpi_value(S) − kpi_value(all)      # ถ้า KPI เป็น %
```
- **การรวมยอดทำที่ MongoDB** (ดู §7.3) — Python รับเฉพาะ `n_u`, `d_u` ต่อหน่วย (≤15 แถว) แล้วรวม/คำนวณสูตร
- `eval_safe`: parser แบบ whitelist (ตัวเลข, `num`, `den`, `+ - * / ( )` เท่านั้น) — **ห้ามใช้ `eval()`**
- ค่าเฉลี่ยข้ามหมวด: `mean(category_kpi)` equal weight เฉพาะหมวดที่มีข้อมูล
- ปัดเศษตาม `decimals` ใน KPI config (default: % 1 ตำแหน่ง, จำนวนเต็ม 0)

### 5.2 Gap to Target
```
ถ้า KPI มี target:
  ถ้าเป็น rate และมี den:
      required_num = ceil(target_fraction × D)     # % → /100, per100k → /100000
      gap_cases    = required_num − N
      gap_pp       = target − current
  ถ้าเป็น count:
      gap_cases    = target − N
  ถ้า direction = lower_better:
      gap_cases    = current − target              # บวก = ต้องลด
      gap_pp       = current − target
```
- แสดง Gap เฉพาะเมื่อ `target` ถูกกำหนดและข้อมูลเพียงพอ (ไม่ใช่ null)
- Gap คำนวณทั้งระดับ selected และ Overall

---

## 6. Config & Schema

### 6.1 โครงสร้างโฟลเดอร์ (ใน container)
```
/app
├─ config/                     # bind-mount (ต้องคงอยู่ข้าม recreate)
│  ├─ settings.json            # ปี default, staleDays, smallSampleThreshold, maxReportsPerQuery, labels
│  ├─ catalog.json             # เมนู 3 ระดับ + reportKey (generate จาก master CSV)
│  ├─ units.json               # 15 หน่วย (generate จาก h_office CSV)
│  └─ schemas/
│     ├─ service-plan.json     # schema ของรายงานในหมวด "ข้อมูลตอบสนอง Service Plan"
│     ├─ promotion-prevention.json
│     ├─ access.json
│     ├─ health-status.json
│     └─ general.json
├─ import/                     # bind-mount (ทางเลือก) สำหรับวางไฟล์ import
├─ logs/                       # bind-mount
├─ backend/                    # FastAPI
└─ frontend/dist/              # static build
```
> **เหตุผลที่ใช้ 5 ไฟล์ตามหมวดหลัก แทน 1 ไฟล์/รายงาน:** ลดจำนวนไฟล์ที่ต้องสแกน/เฝ้า, ยังแก้ด้วยมือได้สะดวก, และไม่เกิดปัญหา file lock/inotify บน container volume

### 6.2 รูปแบบ schema ต่อรายงาน
```json
{
  "schemaVersion": 1,
  "reportKey": "rk-3f9a1c7b2d04",
  "table": "s_colon_screen_w",
  "menu": {
    "main": "ข้อมูลตอบสนอง Service Plan",
    "sub": "ข้อมูลเพื่อตอบสนอง Service Plan สาขามะเร็ง",
    "name": "ผลการคัดกรองมะเร็งลำไส้ใหญ่และลำไส้ตรงด้วยวิธี FIT test (workload)"
  },
  "rowFilter": [],
  "dimensions": { "unit": "hospcode", "year": "b_year", "area": "areacode", "date": "date_com" },
  "periods": [
    { "id": "q1", "label": "ไตรมาส 1", "numerator": ["fitposq1"], "denominator": ["fitnegq1"] },
    { "id": "q2", "label": "ไตรมาส 2", "numerator": ["fitposq2"], "denominator": ["fitnegq2"] },
    { "id": "q3", "label": "ไตรมาส 3", "numerator": ["fitposq3"], "denominator": ["fitnegq3"] },
    { "id": "q4", "label": "ไตรมาส 4", "numerator": ["fitposq4"], "denominator": ["fitnegq4"] }
  ],
  "numerator":   { "aggregate": "sum" },
  "denominator": { "aggregate": "sum" },
  "kpis": [
    { "id": "tested", "label": "ผู้รับคัดกรอง (คน)", "expr": "num + den", "unit": "count", "decimals": 0, "direction": "neutral" },
    { "id": "pos_rate", "label": "% FIT บวก", "expr": "num / (num + den) * 100", "unit": "%", "decimals": 1, "direction": "neutral", "target": null }
  ],
  "primaryKpi": "pos_rate",
  "notes": "num = FIT+, den = FIT−"
}
```
> `numerator.fields`/`denominator.fields` มาจากการรวม `periods[].numerator/denominator` (หรือกำหนดตรง ๆ ถ้าไม่มี period)

### 6.3 ตัวอย่างรายงานที่ใช้ `rowFilter`
```json
{
  "table": "s_epidem",
  "rowFilter": [{ "field": "diag_code", "op": "eq", "value": "B05" }],
  "periods": [
    { "id": "m01", "label": "ม.ค.", "numerator": ["result01"], "denominator": ["target"] }
  ],
  "kpis": [
    { "id": "rate", "label": "อัตราป่วย/แสน", "expr": "num / den * 100000", "unit": "per100k", "decimals": 1, "direction": "lower_better", "target": 50 }
  ]
}
```
> ชื่อฟิลด์ต้องยืนยันกับ DB จริงใน M0 — ห้าม hardcode ในโค้ด

### 6.4 กติกา validation
1. `reportKey` ไม่ซ้ำ และตรงกับ `catalog.json`
2. `table` มีใน catalog และ (ถ้ามี) ใน DB
3. ทุกฟิลด์ที่อ้างถึงมีอยู่จริงใน collection (เทียบ schema cache/ตัวอย่างแถว)
4. `expr` parse ผ่าน whitelist และอ้างเฉพาะ `num`, `den`, ตัวเลข, ตัวดำเนินการ
5. `direction` ∈ {higher_better, lower_better, neutral}
6. `primaryKpi` ต้องมีใน `kpis[]`
7. `periods[].id` ไม่ซ้ำ
8. ไม่ผ่าน → ไม่ apply, แสดง error, log

### 6.5 `reportKey`
- `rk-` + `sha1(main|sub|thaiName|table)[:12]`
- (main, sub, thaiName, table) ซ้ำ (19 คู่) → เติม `-2`, `-3` ตามลำดับแถว CSV
- **เก็บค่าใน `config/catalog.json`** — regenerate ต้องรักษา key เดิมด้วย tuple mapping

### 6.6 การเก็บ schema (canonical + mirror)
| ชั้น | บทบาท |
|---|---|
| ไฟล์ `config/schemas/*.json` (bind-mount) | **canonical source** ที่แก้ด้วยมือได้ |
| `dashboard_meta.schemas` | **mirror** เขียนผ่านทุกครั้งที่ apply/แก้ — ใช้กู้คืน/สำรอง/ตรวจสอบ |
| หน่วยความจำ (app) | โหลดตอน start + reload; ใช้ตอบ API |

- GUI เขียนไฟล์ → mirror → audit
- Manual edit: ไฟล์ → reload → validate → mirror → audit
- ถ้าไฟล์หาย/อ่านไม่ได้ → ใช้ mirror ล่าสุด + แบนเนอร์เตือน (read-only mode)

---

## 7. API & Contracts

### 7.1 Base path
ทุก endpoint อยู่ใต้ `APP_BASE_PATH` (default `/cupli-dashboard`):
```
{BASE}/api/health          (ไม่ต้อง auth)
{BASE}/api/auth/login      POST {password}
{BASE}/api/auth/logout     POST
{BASE}/api/auth/me         GET
{BASE}/api/meta            GET
{BASE}/api/catalog         GET
{BASE}/api/reports/{key}   GET
{BASE}/api/query           POST
{BASE}/api/raw/{key}       GET
{BASE}/api/admin/schemas   GET / PUT / DELETE
{BASE}/api/admin/schemas/import   POST
{BASE}/api/admin/schemas/export   GET ?format=bundle|files
{BASE}/api/admin/reload    POST
{BASE}/api/admin/audit     GET
```
- `APP_BASE_PATH` มาจาก env; ถ้า reverse proxy strip prefix ให้ตั้งเป็น `""`

### 7.2 `GET /api/meta`
```json
{
  "app": "cup-dashboard",
  "basePath": "/cupli-dashboard",
  "bYears": ["2564","2565","2566","2567","2568","2569","2570"],
  "defaultYear": "2569",
  "units": [{ "hospcode": "11142", "name": "โรงพยาบาลลี้" }],
  "coverage": { "configuredReports": 1, "totalReports": 1101, "tablesInDb": null },
  "lastRefresh": "2026-11-26T13:11:00+07:00"
}
```

### 7.3 `POST /api/query`
**Request**
```json
{
  "reportKeys": ["rk-3f9a1c7b2d04"],
  "hospcodes": ["06094","06095"],
  "bYear": "2569",
  "includeOverall": true,
  "includeByUnit": true,
  "includePeriods": true
}
```
- `hospcodes` ว่าง/ไม่ส่ง = ทั้ง 15 หน่วย
- `includeOverall` ต้องเป็น `true` ใน UI (Overall แสดงเสมอ); default true
- จำนวน `reportKeys` ≤ `settings.maxReportsPerQuery`

**Response**
```json
{
  "requestId": "req-01H...",
  "meta": {
    "bYear": "2569",
    "selectedHospcodes": ["06094","06095"],
    "overall": "all_15",
    "generatedAt": "2026-11-27T10:00:00+07:00"
  },
  "reports": [
    {
      "reportKey": "rk-3f9a1c7b2d04",
      "table": "s_colon_screen_w",
      "menu": { "main": "...", "sub": "...", "name": "..." },
      "primaryKpi": "pos_rate",
      "kpis": [
        {
          "id": "pos_rate",
          "label": "% FIT บวก",
          "unit": "%",
          "decimals": 1,
          "direction": "neutral",
          "selected": { "n": 30, "d": 150, "value": 16.7, "gap": null },
          "overall":  { "n": 97, "d": 499, "value": 16.3, "gap": null },
          "delta": 0.4,
          "smallSample": false,
          "hasData": true
        }
      ],
      "byUnit": [
        { "hospcode": "11142", "name": "โรงพยาบาลลี้", "hasData": true, "n": 10, "d": 40, "values": { "pos_rate": 20.0 } },
        { "hospcode": "06089", "name": "รพ.สต.ดงดำ", "hasData": false, "n": null, "d": null, "values": {} }
      ],
      "periods": [
        { "id": "q1", "label": "ไตรมาส 1", "selected": { "n": 8, "d": 40, "value": 16.7 }, "overall": { "n": 20, "d": 100, "value": 16.7 } }
      ],
      "coverage": { "unitsWithData": 12, "unitsTotal": 15, "lastRefreshed": "2026-11-26T13:11:00+07:00" }
    }
  ],
  "rollup": {
    "mode": "equal_weight",
    "byCategory": [
      { "main": "ข้อมูลตอบสนอง Service Plan", "sub": "...", "selected": 16.7, "overall": 16.3, "delta": 0.4, "reportsUsed": 1 }
    ],
    "selected": 16.7,
    "overall": 16.3,
    "delta": 0.4
  }
}
```
**Error**
```json
{ "error": { "code": "VALIDATION_ERROR", "message": "reportKeys เกินกำหนด", "details": [{ "field": "reportKeys", "reason": "max 20" }] } }
```
HTTP codes: 400 validation, 401 unauthenticated, 403 forbidden, 404 not found, 409 config conflict, 500 internal.

### 7.4 `GET /api/reports/{key}`
คืน schema ที่ apply แล้ว + ผลตรวจฟิลด์:
```json
{
  "reportKey": "rk-...",
  "schema": { "...": "ตาม §6.2" },
  "validation": { "ok": true, "missingFields": [], "tableExists": true },
  "coverage": { "hasDataForYear": { "2569": true, "2570": true } }
}
```

### 7.5 `GET /api/raw/{key}?bYear=2569&hospcode=06094&page=1&pageSize=50`
```json
{ "total": 13, "page": 1, "pageSize": 50, "rows": [ { "...": "raw doc" } ] }
```

### 7.6 Admin
- `GET {BASE}/api/admin/schemas` → `{ items: [{reportKey, table, status, updatedAt}], coverage: {...} }`
- `PUT {BASE}/api/admin/schemas/{key}` body = schema JSON → validate + write file + mirror + audit
- `POST {BASE}/api/admin/schemas/import` body = `{ "mode": "merge|replace", "bundle": {...} }`
- `GET {BASE}/api/admin/schemas/export?format=bundle` → ไฟล์ JSON เดียว (สะดวกแก้ด้วย text editor)
- `POST {BASE}/api/admin/reload` → ตรวจ hash ไฟล์ + apply + audit
- `GET {BASE}/api/admin/audit?limit=50&reportKey=...`

### 7.7 Query strategy (Aggregation-first)
ทุกการคำนวณใช้ pipeline ฝั่ง MongoDB แล้วส่งเฉพาะยอด (< 15 แถว/รายงาน) เข้า Python:
```js
db.s_colon_screen_w.aggregate([
  { $match: { b_year: { $in: ["2569", 2569] }, hospcode: { $in: ["06094","06095"] } } },
  { $group: {
      _id: "$hospcode",
      n: { $sum: "$fitposq1" },   // สร้าง accumulator แบบ dynamic จาก schema
      d: { $sum: "$fitnegq1" },
      ...periodSums
  } }
])
```
- Overall: รวม `n_u`, `d_u` ของ ≤15 ผลลัพธ์ใน Python (เทียบเท่า pooled) — ไม่ต้อง query ซ้ำ
- ตารางที่ไม่มี `hospcode`: `$group` ด้วย `_id: null`
- หลีกเลี่ยงการดึงเอกสารดิบมาคำนวณใน Python (ยกเว้นหน้า raw ที่มี pagination)
- ต้องมี index `{ b_year: 1, hospcode: 1 }` — ตรวจ/แนะนำใน M0 (แดชบอร์ดไม่มีสิทธิ์สร้าง index)

---

## 8. Deployment & Architecture

### 8.1 เป้าหมาย
- **Host:** Linux Server **Debian 13 (Trixie)**
- **Runtime:** Docker Engine + Docker Compose (v2)
- **Pattern:** multi-stage Dockerfile (Node build frontend → Python runtime) + `docker-compose.yml`
- **Network:** ใช้ **external Docker network เดิมของ MongoDB** ชื่อ **`mongodb_trixie`** (ยืนยันแล้ว); URI ใช้ชื่อ container (เช่น `mongo:27017`) — **ไม่ expose 27017 สู่ host**
- **Persistence:** bind-mount `config/`, `logs/`, `import/` (ต้องมีจริง ไม่งั้น schema หายเมื่อ recreate)
- **Public URL:** `https://erp-leehospital.moph.go.th/cupli-dashboard/`

### 8.2 Docker network
```yaml
networks:
  mongo_net:
    external: true
    name: ${MONGO_NETWORK}   # ยืนยัน: mongodb_trixie
```
- หา network: `docker inspect <mongo-container> --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}'`
- `.env`:
```dotenv
MONGO_NETWORK=mongodb_trixie
MONGO_URI=mongodb://dashboard_ro:<password>@mongo:27017/data_cup_li?authSource=admin
MONGO_AUDIT_URI=mongodb://dashboard_audit:<password>@mongo:27017/dashboard_meta?authSource=admin
APP_BASE_PATH=/cupli-dashboard
AUTH_ENABLED=true
VIEWER_PASSWORD=<set-me>
ADMIN_PASSWORD=<set-me>
SESSION_SECRET=<random-64-hex>
TZ=Asia/Bangkok
```
- ถ้า MongoDB อยู่บน host เดียวกันแต่ไม่ใช่ container → ใช้ `host.docker.internal` (ต้องเพิ่ม `extra_hosts`) หรือ network mode ที่เหมาะสม; **ห้ามใช้ `localhost`**

### 8.3 Volumes
```yaml
volumes:
  - ./config:/app/config       # จำเป็น: catalog/settings/schemas
  - ./logs:/app/logs
  - ./import:/app/import       # ทางเลือก: วางไฟล์ import
```
- ก่อนรันครั้งแรก: คัดลอกไฟล์ config ตั้งต้นขึ้น host (`config/` ใน image เป็นเพียง seed)
- ห้ามเขียน schema ลง container filesystem โดยไม่มี mount

### 8.4 docker-compose.yml (ร่าง)
```yaml
services:
  dashboard:
    build:
      context: .
      dockerfile: Dockerfile
      args:
        APP_BASE_PATH: /cupli-dashboard
    image: cup-dashboard:0.3
    restart: unless-stopped
    env_file: .env
    environment:
      TZ: Asia/Bangkok
      APP_BASE_PATH: /cupli-dashboard
    volumes:
      - ./config:/app/config
      - ./logs:/app/logs
      - ./import:/app/import
    networks:
      - mongo_net
    expose:
      - "8000"
    # ถ้า reverse proxy อยู่บน host (ไม่ใช่ container):
    # ports:
    #   - "127.0.0.1:8080:8000"
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/cupli-dashboard/api/health')"]
      interval: 30s
      timeout: 5s
      retries: 3

networks:
  mongo_net:
    external: true
    name: ${MONGO_NETWORK}
```
> ถ้า ERP reverse proxy เป็น container: ให้ service นี้ join network ของ proxy ด้วย (เพิ่ม network ที่สอง) และ **ไม่ต้อง publish port**

### 8.5 Dockerfile (multi-stage, ร่าง)
```dockerfile
# ---------- stage 1: build frontend ----------
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
ARG APP_BASE_PATH=/cupli-dashboard
ENV VITE_BASE_PATH=${APP_BASE_PATH}
RUN npm run build

# ---------- stage 2: runtime ----------
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Bangkok
WORKDIR /app
RUN useradd --create-home appuser
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./backend/
COPY --from=web /web/dist ./frontend/dist
COPY config/ ./config/
RUN mkdir -p /app/logs /app/import && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
```
- `APP_BASE_PATH` อ่านในแอป (mount routes/static ใต้ prefix) ไม่ต้องพึ่ง `--root-path`
- non-root user, healthcheck, TZ ไทย

### 8.6 Sub-path `/cupli-dashboard`
| จุด | การตั้งค่า |
|---|---|
| Vite build | `base: process.env.VITE_BASE_PATH` → asset URLs ขึ้นต้น `/cupli-dashboard/` |
| React Router | `basename = import.meta.env.BASE_URL.replace(/\/$/,'')` |
| API client | `const API = import.meta.env.BASE_URL + 'api'` |
| FastAPI | mount routes + `StaticFiles` ใต้ `settings.base_path`; SPA fallback |
| Cookie | `Path={APP_BASE_PATH}` |
| Health | `{BASE}/api/health` |

**Reverse proxy (nginx) — ตัวอย่างที่คง prefix:**
```nginx
location /cupli-dashboard/ {
    proxy_pass http://cup-dashboard:8000;   # ไม่มี path ต่อท้าย → คง prefix เดิม
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-Prefix /cupli-dashboard;
}
```
- ถ้า proxy ทำ **strip prefix** → ตั้ง `APP_BASE_PATH=""` + build frontend ด้วย base `/` และ proxy_pass ต้องชี้ path ตามที่ strip
- **ยืนยันแล้ว (2026-11-27):** reverse proxy = **nginx** · โฮสต์ `erp-leehospital.moph.go.th` **ไม่มี SSO** ครอบ (แอปอื่น เช่น `/mrs` มี login ของตัวเอง) → แดชบอร์ดใช้ auth ของตัวเอง (`AUTH_ENABLED=true`)
- **ยังต้องตรวจตอนติดตั้ง (M4):** nginx config เดิมคงหรือ strip prefix `/cupli-dashboard` — ถ้า strip ให้ตั้ง `APP_BASE_PATH=""` และ build frontend ด้วย base `/`

### 8.7 MongoDB users (ผู้ใช้จัดการเอง)
| User | สิทธิ์ |
|---|---|
| `dashboard_ro` | `read` บน `data_cup_li` |
| `dashboard_audit` | `readWrite` บน `dashboard_meta` |

---

## 9. Non-Functional Requirements

| ID | ข้อกำหนด | เกณฑ์ |
|---|---|---|
| NFR-D01 | Performance | หน้าแรก < 2 วินาที; query ≤ 20 รายงาน ใช้ aggregation (ไม่ดึงแถวดิบ) |
| NFR-D02 | Read-only | ไม่มีโค้ดเขียน collection ข้อมูล; ใช้ user `read` |
| NFR-D03 | Secrets | ไม่มี secret ในโค้ด/ไฟล์ที่ commit |
| NFR-D04 | ภาษา | UI ไทย · ตัวเลข `th-TH` |
| NFR-D05 | Responsive | ใช้งานได้ ≥ 768px |
| NFR-D06 | Robustness | config ผิด → ใช้ last-good + แจ้ง error; ไม่ crash |
| NFR-D07 | Observability | log คำขอ/ข้อผิดพลาด; audit ครบ |
| NFR-D08 | Testability | unit test ตัวคำนวณ KPI (pooled, equal-weight, missing, div-by-zero, gap) |
| NFR-D09 | Portability | **container image เดียวรันได้บน Linux (amd64)**; ไม่ผูก Windows |
| NFR-D10 | Maintainability | เพิ่มรายงาน = เพิ่ม schema + catalog โดยไม่แก้โค้ด |
| NFR-D11 | Sub-path | ทำงานใต้ `/cupli-dashboard/` ครบ (asset/router/api/cookie) |
| NFR-D12 | Data persistence | schema/config ต้องรอดจากการ recreate container (bind-mount + mirror) |
| NFR-D13 | Startup | container พร้อมภายใน 30 วินาที; healthcheck ผ่าน |

---

## 10. Security

- Auth 2 ระดับ (viewer/admin) ด้วย session cookie; `Path=/cupli-dashboard`
- Rate limit login (เช่น 5 ครั้ง/นาที/IP) — พิจารณา
- CSRF protection สำหรับ admin endpoints (double-submit token)
- ตรวจ `expr` แบบ whitelist เท่านั้น; ไม่มี `eval()`
- ไม่ส่ง `MONGO_URI` ไป browser; frontend คุยผ่าน API
- Container: non-root, ไม่ publish MongoDB port, secret ผ่าน env
- Audit เก็บ before/after (schema เป็น metadata ไม่ใช่ข้อมูลผู้ป่วย)

---

## 11. แผนงาน

| เฟส | Deliverable | ตรวจรับ (Acceptance) |
|---|---|---|
| **M0** (~1 วัน) | scaffold backend/frontend, Dockerfile + compose, `make_catalog.py`, `survey_db.py`, ต่อ Mongo ผ่าน external network, `/api/health` ใต้ base path | `docker compose up` ผ่าน · colon 2569 = 12 แถว รวม 97/499 · catalog 1,058 ตาราง / 1,101 แถว · **รายงานผล index ที่มี/ที่แนะนำ `{b_year,hospcode}`** · survey ทุก collection |
| **M1** (~1.5 วัน) | เมนู 3 ระดับ + hospcode multi-select + Overall + KPI engine + aggregation pipeline (FR-D01–D06) | pooled ตรงมือ; Overall ถูกต้อง; response < 2 วิ |
| **M2** (~1.5 วัน) | หน้าภาพรวม compact/matrix, กราฟ, roll-up, drill-down, freshness, raw (FR-D07–D13) | ทุกตัวเลขสอดคล้องกัน; 2570 ติดป้าย |
| **M3** (~2 วัน) | Admin editor + import/export + reload on-demand + audit + mirror (FR-D14–D16) | แก้ GUI/ไฟล์มือ → audit ครบ; ค่าเปลี่ยนทันที; schema รอด recreate |
| **M4** (~1 วัน) | Auth 2 ระดับ, export CSV, reverse proxy + sub-path, deploy บน Debian 13 | เข้าใช้ที่ `/cupli-dashboard/` ได้จริง; viewer/admin แยกสิทธิ์; Excel ไทยถูกต้อง |

**รวมประมาณ 7–8 วันทำงาน** (ไม่รวมเวลายืนยัน schema/ข้อมูลแต่ละรายงาน)

---

## 12. ความเสี่ยงและประเด็นเปิด

| ประเด็น | ผลกระทบ | แนวทาง |
|---|---|---|
| **ตารางใช้ร่วมหลายรายงาน** (32 ตาราง; `s_epidem` 9 รายงาน) | สูง | M0 survey หา discriminator; schema รองรับ `rowFilter`; ไม่มี → ป้าย "แยกไม่ได้" |
| **Sub-path / nginx prefix** — ใช้ nginx แล้ว แต่ยังไม่ทราบว่า config เดิมคงหรือ strip prefix | สูง | `APP_BASE_PATH` ยืดหยุ่น + ตรวจ nginx config ตอนติดตั้ง (M4) |
| Container recreate แล้ว schema หาย | สูง | bind-mount `config/` + mirror DB + startup check เตือน |
| MongoDB network/ชื่อ container ไม่ตรง | กลาง | ใช้ external network + env `MONGO_NETWORK`; ตรวจใน M0 |
| Index missing → full scan | กลาง | survey + ส่งคำแนะนำให้ฝ่ายข้อมูล (แดชบอร์ดไม่มีสิทธิ์สร้าง) |
| master CSV คุณภาพต่ำ (131 แถวขาด ID, 19 ชื่อซ้ำ, 32 ตารางซ้ำ) | กลาง | generate `reportKey` + เก็บถาวร + validation |
| ข้อมูล 1,058 ตารางยังไม่ครบ | กลาง | survey coverage; UI แสดง "ยังไม่มีข้อมูล" |
| บางตารางไม่มี `hospcode`/`b_year` | กลาง | ปิดตัวกรอง + ป้ายสถานะ |
| ร้อยละไม่มีตัวหารชัด | กลาง | ระบุ denominator ใน schema; ไม่มี → mean + ป้าย |
| ตัวเลขน้อย (n < 30) | กลาง | ⚠ ตัวอย่างเล็ก |
| ~~ERP มี SSO~~ | — | **ยืนยันแล้ว: ไม่มี SSO** — แดชบอร์ดใช้ auth ของตัวเอง |

### ประเด็นที่ยังต้องตัดสิน (ไม่บล็อก M0)
1. ตัวกรองหน่วยจัดกลุ่มตามอำเภอ/ตำบลหรือไม่ (จาก `areacode`)
2. multi-year selection ในหน้าหลัก หรือแยกหน้าเปรียบเทียบปี
3. รูปแบบ export เพิ่มเติม (xlsx) และ naming
4. nginx config เดิมคงหรือ strip prefix `/cupli-dashboard` (ตรวจตอนติดตั้ง M4)

---

## 13. ภาคผนวก

### A. สถิติข้อมูลที่ตรวจแล้ว (2026-11-27)
| รายการ | ค่า |
|---|---|
| master rows | 1,101 |
| main categories | 5 |
| sub categories | 51 |
| unique tableName | 1,058 |
| tables used by >1 report | 32 (43 extra rows) |
| report rows missing IDs | 131 |
| reports with %/rate wording | 548 (49.8%) |
| units | 15 |
| colon 2569 | 12 rows · FIT+ 97 · FIT− 499 |
| colon 2570 | 1 row (`06094`) |

### B. Glossary
| คำ | ความหมาย |
|---|---|
| **Pooled** | รวมตัวตั้ง/ตัวหารของทุกหน่วยที่เลือกแล้วคำนวณครั้งเดียว |
| **Equal weight** | รวมค่าระดับหมวดด้วยค่าเฉลี่ยธรรมดา |
| **Overall** | ค่าจากทั้ง 15 หน่วยของ CUP ลี้ |
| **Δ (pp)** | ผลต่าง KPI เป็น percentage point |
| **Gap to Target** | จำนวนที่ต้องทำเพิ่ม/ลดเพื่อถึงเป้าหมาย |
| **reportKey** | รหัสภายในที่ generate เพื่อระบุรายงาน 1 แถวใน master CSV |
| **rowFilter** | เงื่อนไขกรองแถวสำหรับรายงานที่ใช้ตารางร่วม |
| **periods** | การแบ่งช่วงเวลา (ไตรมาส/เดือน) ตาม schema |
| **mirror** | สำเนา schema ใน `dashboard_meta.schemas` เพื่อกู้คืน/สำรอง |
| **last-good** | config ล่าสุดที่ผ่าน validation และระบบยังใช้อยู่ |

### C. ลำดับงานถัดไป
1. อนุมัติ PRD v0.3
2. เริ่ม M0: scaffold + Docker + survey (อ่าน DB อย่างเดียว)
3. ส่งผล survey + คำแนะนำ index + ตัวอย่าง schema นำร่อง (colon)
4. ยืนยันรายละเอียด reverse proxy กับทีม ERP ก่อน M4

---

*เอกสารฉบับร่าง — ชื่อฟิลด์จริงของแต่ละตารางต้องยืนยันกับ DB ใน M0 ก่อนนำไปใช้*
