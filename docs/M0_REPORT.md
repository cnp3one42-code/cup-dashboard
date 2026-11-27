# M0 Report — CUP Dashboard

> **วันที่:** 2026-11-27
> **สถานะ:** M0 เสร็จ (ยกเว้น Docker build/run — เครื่อง dev ไม่มี Docker)
> **อ้างอิง:** `PRD_DASHBOARD.md` v0.3.1

---

## 1. สิ่งที่สร้างใน M0

```
cup-dashboard/
├─ .env.example                  # คีย์ทั้งหมด (ไม่แตะ .env จริงของผู้ใช้)
├─ .gitignore / .dockerignore
├─ Dockerfile                    # multi-stage (node build → python runtime)
├─ docker-compose.yml            # external network mongodb_trixie
├─ config/
│  ├─ settings.json
│  ├─ catalog.json               # 1,101 รายงาน / 5 หมวดหลัก / 51 หมวดย่อย
│  ├─ units.json                 # 15 หน่วย
│  └─ schemas/                   # 5 ไฟล์ตามหมวดหลัก (ยังว่าง — เติมใน M1)
├─ scripts/
│  ├─ make_catalog.py            # CSV → catalog.json + units.json (idempotent)
│  └─ survey_db.py               # read-only DB survey → docs/SURVEY.md
├─ backend/
│  ├─ requirements.txt
│  └─ app/{config,db,main}.py    # FastAPI: /api/health,/api/meta,/api/catalog
├─ frontend/                     # Vite + React + TS + (ECharts จะเพิ่มใน M1)
│  └─ dist/                      # build ใต้ /cupli-dashboard/
├─ deploy/nginx.conf.example
└─ docs/
   ├─ SURVEY.md                  # ผลสำรวจจริง
   └─ M0_REPORT.md               # ไฟล์นี้
```

---

## 2. ผลตรวจรับ M0

| ข้อ | ผล | หลักฐาน |
|---|---|---|
| โครงโปรเจกต์ + config + .env.example | ✅ | JSON 6 ไฟล์ parse ผ่าน |
| git init + remote origin | ✅ | `origin` = github.com/cnp3one42-code/cup-dashboard · remote มี commit เริ่มต้น `cd14be7` (LICENSE, README.md) → merge ใน step 7 |
| `.env` ถูก ignore | ✅ | `git check-ignore .env` ผ่าน |
| catalog + units | ✅ | 1,101 rows · 1,058 tables · 5 main · 51 sub · 15 units · reportKey ไม่ซ้ำ · รันซ้ำ key เดิม |
| DB survey | ✅ | ดู §3 |
| colon 2569 | ✅ | 12 แถว · FIT+ 97 · FIT− 499 |
| backend API | ✅ | `/cupli-dashboard/api/health` (db=ok) · `/meta` · `/catalog` (200, 426 KB) · ไม่มี prefix = 404 |
| frontend build | ✅ | `dist/index.html` อ้าง `/cupli-dashboard/assets/*` · เสิร์ฟผ่าน backend ได้ 200 |
| Docker build/run | ⏸ **deferred** | เครื่อง dev ไม่มี Docker → build/run บน Debian 13 (M4) · ตรวจแล้วเฉพาะ YAML/ไฟล์ |

---

## 3. ผลสำรวจฐานข้อมูล (read-only, MongoDB 8.0.19)

### 3.1 Coverage
| รายการ | ค่า |
|---|---|
| ตารางใน catalog | 1,058 |
| มีข้อมูลใน DB | **613** |
| ยังไม่มีใน DB | **445** |
| collections ที่มีข้อมูลปี 2569 | 594 |
| จำนวนเอกสารสูงสุดต่อ collection | 297 |
| ทุก collection มี `b_year` + `hospcode` | ใช่ (613/613) |

> ข้อมูลเล็กมาก (≤ 297 docs/collection) → aggregation ฝั่ง MongoDB เร็วมาก; index ไม่ใช่คอขวดในทางปฏิบัติ

### 3.2 Index
- collections ที่มี index ครอบ `{ b_year: 1, hospcode: 1 }`: **0 / 613**
- `s_colon_screen_w` มี `_id_`, `b_year_1`, `year_1` — ยังไม่มี compound
- **ข้อเสนอ:** ให้ฝ่ายข้อมูลสร้าง `{ b_year: 1, hospcode: 1 }` บน collection ที่ dashboard ใช้งานหลัก (แดชบอร์ดไม่มีสิทธิ์สร้าง index)

### 3.3 ตารางที่ถูกใช้หลายรายงาน (shared tables)
| กลุ่ม | จำนวน | รายละเอียด |
|---|---|---|
| shared tables ทั้งหมดใน catalog | 32 | |
| มีข้อมูลใน DB | 10 | |
| **แยกข้อมูลได้** (มี `id` หลายชุด) | **1** | `s_epi_complete` — 4 ids, 81 docs |
| **แยกไม่ได้** (`id` ชุดเดียว) | **9** | `s_epidem` (9 รายงาน แต่มี id เดียว 99 docs), `s_hygiene_death`, `s_anc_hb`, `s_cigarette3year10`, `s_hepatitis_c_ca`, `s_hepatitis_c_cir`, `s_mental_group`, `s_new_hep_b`, `s_op_instype_all` |
| ยังไม่มีใน DB | 22 | |

**สรุป:** ข้อมูลปัจจุบันเก็บได้เพียงรายงานเดียวต่อตาราง (ยกเว้น `s_epi_complete`) — รายงานที่เหลือในตารางเดียวกันจะไม่มีข้อมูลแยก
**ต้องขอจากฝ่ายข้อมูล:** (1) แยก collection ต่อรายงาน หรือ (2) เพิ่มฟิลด์ระบุรายงาน (`report_id`) ในทุกแถว หรือ (3) ส่ง mapping `id → รายงาน` ของ `s_epi_complete`
**ระหว่างรอ:** dashboard จะแสดงป้าย "ข้อมูลร่วมตาราง — ยังแยกไม่ได้" (ไม่แสดงตัวเลขซ้ำโดยไม่แจ้ง)

### 3.4 ฟิลด์ที่ใช้เป็น `rowFilter` ได้
พบ `diagcode` ใน 8 collections: `s_death_diag_sex_age`, `s_pm25_age_sex`, `s_pm25_age`, `s_ttm29`, `s_ttm30`, `s_ttm28`, `s_tcm6`, `s_tcm3`
→ schema รองรับ `rowFilter` อยู่แล้ว; ชื่อฟิลด์จริงต้องยืนยันเป็นรายรายงาน

---

## 4. Deployment notes

- **Network:** `mongodb_trixie` (ยืนยันแล้ว) — backend ต่อ MongoDB ด้วยชื่อ container ไม่ expose 27017
- **nginx:** ยืนยันว่าใช้ nginx · ต้องตรวจตอนติดตั้งว่าคงหรือ strip prefix `/cupli-dashboard` (มีตัวอย่างทั้งสองแบบใน `deploy/nginx.conf.example`)
- **SSO:** โฮสต์ไม่มี SSO → แดชบอร์ดใช้ auth ของตัวเอง (`AUTH_ENABLED=true`)
- **Volumes:** `config/`, `logs/`, `import/` ต้อง bind-mount (compose ตั้งไว้แล้ว)
- **Docker:** เครื่อง dev ไม่มี Docker → ขั้น build/run จะทำบน Debian 13 (M4)

---

## 5. สิ่งที่ผู้ใช้ต้องเตรียม (ไม่บล็อก M1)

1. **`.env` ของโปรเจกต์นี้** — ปัจจุบันมีแค่ `MONGO_URI`, `PROVINCE_CODE`
   ต้องเพิ่ม: `APP_BASE_PATH=/cupli-dashboard`, `AUTH_ENABLED=true`, `VIEWER_PASSWORD`, `ADMIN_PASSWORD`, `SESSION_SECRET`, `MONGO_NETWORK=mongodb_trixie`
   (ดู `.env.example`) — M0 ทดสอบโดย override `APP_BASE_PATH` ผ่าน env ชั่วคราว
2. **MongoDB users แยกสิทธิ์** — `dashboard_ro` (read `data_cup_li`) และ `dashboard_audit` (readWrite `dashboard_meta`)
3. **คำตอบเรื่อง shared tables** (ข้อ 3.3) จากฝ่ายข้อมูล
4. **ตรวจ nginx config** ของโฮสต์เรื่อง prefix

---

## 6. งานถัดไป (M1)

1. เขียน schema นำร่อง `s_colon_screen_w` ลง `config/schemas/service-plan.json`
2. KPI engine + MongoDB aggregation pipeline (`$match`/`$group`/`$sum`)
3. เมนู 3 ระดับ + hospcode multi-select + Overall baseline
4. หน้าภาพรวม/ตารางเปรียบเทียบ (compact + matrix)

---

## 7. ข้อจำกัดของรายงานนี้

- จำนวนแถวต่อปีมาจาก aggregation; `estimated_document_count` เป็นค่าประมาณ
- ฟิลด์ตัวอย่างอ่านจากเอกสารแรกของ collection (อาจไม่ครบทุกแถว)
- ยังไม่ได้ตรวจ nginx config จริงของเซิร์ฟเวอร์
- ยังไม่ได้ build Docker image (รอ Debian 13)
