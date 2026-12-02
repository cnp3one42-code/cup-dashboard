# CUP ลี้ Dashboard — Handoff (บันทึกส่งต่องาน)

**Workspace:** `/Users/chin/cup-dashboard` (branch `main`)
**Stack:** FastAPI (Python) + React/Vite + ECharts + MongoDB (local)
**Base path:** `/cup-dashboard` · **URL:** http://127.0.0.1:8010/cup-dashboard/
**อัปเดตล่าสุด:** 2026-12-02

---

## 1. สถานะปัจจุบัน (สรุปสั้น)

| เรื่อง | สถานะ |
|---|---|
| ฐานข้อมูล `data_cup_li_2` | 931 collections · 35,765 เอกสาร · dataSize ~14 MB |
| Schema ที่ generate ไว้ | **957 รายงาน** (อัตรา 320 / หน่วยนับ 637) |
| เกจ์บนแดชบอร์ด | **แสดงเฉพาะตัวชี้วัดอัตรา (%/ratio)** — รายงานหน่วยนับไม่ถูกวาดเป็นเกจ์ (โดยเจตนา หลัง `adbc089`) |
| เกณฑ์ "ผ่าน/สี" ของแต่ละตาราง | ⏳ **รอหน่วยเหนือกำหนด** |
| master CSV | เพิ่ม 8 คอลัมน์ท้ายแล้ว (เว้นว่าง) รอเติมเกณฑ์ |
| ดัมป์ MongoDB ย้ายเครื่อง | ✅ พร้อม (`exports/mongodb_<ts>/` + `.zip`) |

> **สาเหตุที่เกจ์ "ไม่แสดงข้อมูล" = ถูกต้องตามดีไซน์ปัจจุบัน** ไม่ใช่บั๊ก: ถ้าเลือก/ไม่มีรายงานที่เป็นอัตรา จะไม่มีเกจ์ และรายงานหน่วยนับไปโผล่ในกล่อง "รายงานหน่วยนับ" แทน

---

## 2. สิ่งที่ทำในรอบนี้ (2026-12-02)

### 2.1 วินิจฉัยปัญหาเกจ์
ต้นเหตุ 2 ชั้น:
1. **เดิม** — เอาค่าดิบต่างชนิด (คน+ครั้ง+โดส) มา sum แล้วยัดเป็น % → เกจ์เพี้ยน เช่น `83266327902.6%`
2. **หลัง `adbc089`** — ปิดการบวก แล้วโชว์แค่ %/ratio → รายงานหน่วยนับหายจากเกจ์ทั้งหมด → ดูเหมือน "เกจ์ว่าง"

### 2.2 ค้นพบ "อัตราที่ซ่อนอยู่"
ตารางที่ถูกจัดเป็นหน่วยนับหลายตัว **มีคู่ เศษ/ส่วน อยู่ในตารางจริง** แต่ `scripts/generate_schemas.py:115` หาคอลัมน์ชื่อ `result` แบบเป๊ะตัว จึงจับไม่ได้

```
s_ht_screen_pop_age :  result_group2 / pop_group2   ← อัตราคัดกรอง
s_envocc19          :  result1        / target1
```

สแกนพบ **180 จาก 610 ตาราง** ที่จับคู่ได้ (154 = `result*/target*`, 22 = `result*/pop*`, 6 = service/pop)
→ ถ้าปรับกติกาจับคู่ จะปลดล็อกจาก count → % ได้อีก ~180 → **เกจ์ได้รวม ~500/957 (~52%)**

### 2.3 ดีไซน์ roll-up ที่ตกลง (นับผ่าน/ไม่ผ่าน ขึ้นทีละชั้น)

```
ชั้น 0  ตาราง (รายงาน)   → กำหนดสูตรต่อตาราง: นับ หรือ ร้อยละ + เกณฑ์สีของตัวเอง
                          → ผ่าน / ไม่ผ่าน + สี
ชั้น 1  หมวดหมู่ย่อย      → (จำนวนตารางที่ผ่าน ÷ จำนวนตาราง) × 100  → สี 60/80
ชั้น 2  หมวดหมู่ใหญ่ (5)  → (จำนวนหมวดย่อยที่ผ่าน ÷ จำนวนหมวดย่อย) × 100 → สี 60/80 (เกจ์ overall)
```

เกณฑ์สี: `< 60` = 🔴 แดง · `60 – < 80` = 🟡 เหลือง · `≥ 80` = 🟢 เขียว
ค่าเริ่มต้น: **ผ่าน = เขียว** (รอยืนยัน)

หัวใจ: ชั้น 1 ขึ้นไป "ค่าที่ไหลขึ้น" เป็น **ร้อยละที่ผ่าน** ไม่ใช่ค่าดิบ → เทียบข้ามตารางที่หน่วยต่างกันได้ถูกต้อง

> **ยังไม่ implement** — รอเกณฑ์จากหน่วยเหนือ (ตารางไหนเข้านับ + เป้า/เกณฑ์ของแต่ละตาราง) เพราะจำนวนต่อหมวดย่อยจะลดลงอีก

### 2.4 เพิ่มคอลัมน์เกณฑ์ใน master CSV
`opendata_master_table_version2.csv` — ต่อท้าย `source_table` อีก 8 คอลัมน์ (ค่าว่างทุกแถว):

```
...,source_table,gauge_flag,measure_kind,direction,yellow_at,green_at,target_value,pass_at,note
```

| คอลัมน์ | ใส่ได้ | ความหมาย |
|---|---|---|
| `gauge_flag` | TRUE/FALSE | ใช้คำนวณในเกจ์หรือไม่ (FALSE = เก็บไว้ดู) |
| `measure_kind` | percent/count | ชนิดค่าที่คิดสี |
| `direction` | higher_better/lower_better | ทิศทางยิ่งมาก/น้อยยิ่งดี |
| `yellow_at` | number | ≥ค่านี้=เหลือง (ต่ำกว่า=แดง) |
| `green_at` | number | ≥ค่านี้=เขียว |
| `target_value` | number | เป้าอ้างอิง (ไม่บังคับ) |
| `pass_at` | number | เกณฑ์ "ผ่าน" ถ้า ≠ เขียว (ไม่บังคับ) |
| `note` | text | ที่มา/ผู้กำหนด |

- ตรวจแล้ว: 971 แถว × 17 คอลัมน์ · 9 คอลัมน์เดิมเหมือนเดิมทุกไบต์ · CRLF/ไม่มี BOM คงเดิม
- สำรองเดิมไว้ที่ `opendata_master_table_version2.csv.bak`
- **ตารางซ้ำ 31 ตัว** (ตารางเดียวหลายรายงาน) ต้องใส่ค่าเหมือนกันทุกแถวที่ `source_table` ตรงกัน

### 2.5 ดัมป์ MongoDB เป็น textfile (ย้ายไป production)
เครื่องนี้**ไม่มี** mongodump/mongoexport → เขียนสคริปต์ pymongo (read-only) แทน

- `scripts/dump_mongo_json.py` → ดัมป์เป็น Extended JSON
- `scripts/restore_mongo_json.py` → restore (รองรับทั้งไฟล์เดียวและโฟลเดอร์)
- เอาต์พุต (`exports/mongodb_<ts>/`, ถูก gitignore):
  - `data_cup_li_2.json` — ไฟล์เดียว ทุก collection (17.08 MiB)
  - `data/<collection>.jsonl` — 931 ไฟล์ (1 เอกสาร/บรรทัด)
  - `manifest.csv`, `README.txt` + `exports/mongodb_<ts>.zip` (1.98 MiB)
- **ตรวจ round-trip แล้ว**: restore เข้า temp DB → 931/931 collections · 0 mismatch · เอกสารตรงกันเป๊ะ (ObjectId/date คงชนิด) → drop temp ทิ้ง

---

## 3. วิธีทำ (commands)

```bash
# backend
.venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8010 --reload

# frontend (dev)
cd frontend && VITE_BASE_PATH=/cup-dashboard npm run dev     # http://localhost:5173/cup-dashboard/

# frontend (production build เสิร์ฟผ่าน backend)
cd frontend && VITE_BASE_PATH=/cup-dashboard npm run build

# ดัมป์ MongoDB → textfile
.venv/bin/python scripts/dump_mongo_json.py

# restore เข้าเครื่อง production
.venv/bin/python scripts/restore_mongo_json.py --file exports/mongodb_<ts>/data_cup_li_2.json --drop

# generate schema ใหม่ (เมื่อ CSV/DB เปลี่ยน)
.venv/bin/python scripts/make_catalog.py
.venv/bin/python scripts/generate_schemas.py
```

- DB ต้องรันอยู่ (`.env` → `MONGO_URI=mongodb://localhost:27017/data_cup_li_2`)
- login: `admin / admin123` หรือ `viewer / viewer123` (`AUTH_ENABLED=true`)

---

## 4. สิ่งที่รอ / ต่อไป

1. ⏳ **รอหน่วยเหนือ**: ตารางใดจะ "นับในเกจ์" + เป้า/เกณฑ์ของแต่ละตาราง (ไฟล์ `PP_Indicators_30_Master_Report.csv` ช่วยได้ แต่คอลัมน์เป้าเป็นข้อความ ไม่ใช่ตัวเลข)
2. เติม 8 คอลัมน์ใน master CSV ตามเกณฑ์ที่ได้ → gen catalog/schema ใหม่
3. Implement roll-up 3 ชั้น (เกจ์หมวดย่อย/หมวดใหญ่ = ร้อยละที่ผ่าน) — **หลังอนุมัติเกณฑ์**
4. (ตัวเลือก) ปรับกติกาจับคู่ `result*/pop*`,`result*/target*` ใน `generate_schemas.py` → ปลดล็อก ~180 เกจ์ (ควรมีหน้า review ให้คนยืนยันคู่)
5. `git push origin main` (ถ้ายัง push ไม่ได้จาก sandbox)

---

## 5. ข้อควรระวัง (สำคัญ)

1. **Shell env ชนะ `.env`** — `config.py` ใช้ `load_dotenv(override=False)` ถ้า terminal มี `export MONGO_URI=...` ค้าง จะทับ `.env` ให้ `env -u MONGO_URI ...` ก่อนรัน
2. **sandbox รันเซิร์ฟเวอร์ค้าง/เขียนแหล่งอื่นไม่ได้** — ใช้พอร์ตชั่วคราวแล้ว kill หรือรันบน terminal จริง
3. **sandbox push git อาจถูกบล็อก auth** — ให้ user รัน `git push` เอง
4. `exports/` และ `.thclaws/` ถูก gitignore → **ดัมป์/state ไม่ถูก commit** ต้องคัดลอกเอง
5. frontend build ต้อง `VITE_BASE_PATH=/cup-dashboard` ให้ตรงกับ `APP_BASE_PATH`
6. ดัมป์ `_id` เป็น ObjectId → import ทับของเดิมจะ duplicate key; ใช้ `--drop` หรือ drop collection ก่อน

---

## 6. ไฟล์หลักที่ต้องรู้

- **backend:** `main.py` (routes), `config.py`, `query.py`, `schemas.py`, `formula.py`, `auth.py`, `db.py`
- **frontend:** `src/App.tsx`, `src/api.ts`, `src/OverviewGauge.tsx`, `src/GaugeDrill.tsx`, `src/OverviewChart.tsx`, `src/TrendChart.tsx`, `src/index.css`
- **config:** `config/settings.json`, `config/catalog.json`, `config/units.json`, `config/schemas/*.json`
- **scripts:** `scripts/make_catalog.py`, `scripts/generate_schemas.py`, `scripts/dump_mongo_json.py`, `scripts/restore_mongo_json.py`, `scripts/export_csv.py`, `scripts/survey_db.py`
- **ข้อมูลต้นทาง:** `opendata_master_table_version2.csv` (เพิ่มคอลัมน์เกณฑ์แล้ว), `h_office_cup_li.csv`, `opendata_dashboard_schemas.json`, `PP_Indicators_30_Master_Report.csv`
- **เอกสาร:** `docs/HANDOFF.md` (ไฟล์นี้), `docs/M1_REPORT.md`, `PRD_DASHBOARD.md`, `REPORT_SELECTION_DESIGN.md`
