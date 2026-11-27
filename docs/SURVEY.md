# DB Survey — CUP Dashboard

Generated: 2026-11-27T06:25:31+00:00
Database: `data_cup_li` · MongoDB 8.0.19

## ข้อค้นพบสำคัญ

- ตารางที่มีข้อมูลใน DB: **613 / 1058** (ยังไม่มี: 445)
- collections ที่มีข้อมูลปี 2569: **594**
- จำนวนเอกสารสูงสุดต่อ collection: **297** (ข้อมูลเล็กมาก — aggregation เร็ว)
- shared tables ที่มีใน DB: **10** · แยกข้อมูลได้ (id หลายชุด): **1** · แยกไม่ได้ (id เดียว): **9** · ยังไม่มีใน DB: **22**
  - แยกได้: `s_epi_complete` (4 ids)
- collections ที่มีฟิลด์ `diagcode` (ใช้เป็น rowFilter ได้): `s_death_diag_sex_age`, `s_pm25_age_sex`, `s_pm25_age`, `s_ttm29`, `s_ttm30`, `s_ttm28`, `s_tcm6`, `s_tcm3`

## Coverage

| รายการ | ค่า |
|---|---|
| ตารางใน catalog | 1058 |
| มีอยู่ใน DB | 613 |
| ไม่มีใน DB | 445 |
| หน่วยบริการ | 15 |

## ตรวจสอบตารางต้นแบบ `s_colon_screen_w`

| ปีงบ | แถว | FIT+ | FIT− |
|---|---|---|---|
| 2569 | 12 | 97 | 499 |
| 2570 | 1 | 0 | 3 |

## ตารางที่ถูกใช้หลายรายงาน (shared tables)

| ตาราง | จำนวนรายงาน | มีใน DB | id distinct | พบตัวแยกข้อมูล | ฟิลด์ที่พบ |
|---|---|---|---|---|---|
| `s_epidem` | 9 | ใช่ | 1 | ไม่พบ | – |
| `s_epi_complete` | 4 | ใช่ | 4 | ไม่พบ | – |
| `s_f10_smiv_bst` | 3 | ไม่ | – | ไม่พบ | – |
| `s_hygiene_death` | 3 | ใช่ | 1 | ไม่พบ | – |
| `s_anc_hb` | 2 | ใช่ | 1 | ไม่พบ | – |
| `s_child_mom_hepb` | 2 | ไม่ | – | ไม่พบ | – |
| `s_cigarette3year10` | 2 | ใช่ | 1 | ไม่พบ | – |
| `s_cmi_dead` | 2 | ไม่ | – | ไม่พบ | – |
| `s_cmi_dead_drg` | 2 | ไม่ | – | ไม่พบ | – |
| `s_cmi_dead_mdc` | 2 | ไม่ | – | ไม่พบ | – |
| `s_cmi_referin` | 2 | ไม่ | – | ไม่พบ | – |
| `s_cmi_summary_drg` | 2 | ไม่ | – | ไม่พบ | – |
| `s_cmi_summary_mdc` | 2 | ไม่ | – | ไม่พบ | – |
| `s_hepatitis_b_ca` | 2 | ไม่ | – | ไม่พบ | – |
| `s_hepatitis_c_1found` | 2 | ไม่ | – | ไม่พบ | – |
| `s_hepatitis_c_ca` | 2 | ใช่ | 1 | ไม่พบ | – |
| `s_hepatitis_c_cir` | 2 | ใช่ | 1 | ไม่พบ | – |
| `s_hepc_f11` | 2 | ไม่ | – | ไม่พบ | – |
| `s_ht_control_new` | 2 | ไม่ | – | ไม่พบ | – |
| `s_hygiene_diagnosis` | 2 | ไม่ | – | ไม่พบ | – |
| `s_mental_group` | 2 | ใช่ | 1 | ไม่พบ | – |
| `s_new_hep_b` | 2 | ใช่ | 1 | ไม่พบ | – |
| `s_op_instype_all` | 2 | ใช่ | 1 | ไม่พบ | – |
| `s_pm25_2_in_week` | 2 | ไม่ | – | ไม่พบ | – |
| `s_psychoactive_coverage` | 2 | ไม่ | – | ไม่พบ | – |
| `s_r506_mental1` | 2 | ไม่ | – | ไม่พบ | – |
| `s_r506_mental3_2` | 2 | ไม่ | – | ไม่พบ | – |
| `s_referout` | 2 | ไม่ | – | ไม่พบ | – |
| `s_rlu_lab_hba1c_repeat_90day` | 2 | ไม่ | – | ไม่พบ | – |
| `s_school3` | 2 | ไม่ | – | ไม่พบ | – |
| `s_selfharm_times` | 2 | ไม่ | – | ไม่พบ | – |
| `s_vision2020` | 2 | ไม่ | – | ไม่พบ | – |

## Index

- มี index ที่ครอบ `{ b_year: 1, hospcode: 1 }`: **0** collections
- ยังขาด: **613** collections

รายการแรกที่ยังขาด (สูงสุด 50):

- `s_stroke_admit_death`
- `s_copd_death15`
- `s_stemi_death`
- `s_i2025_ldl`
- `s_i6069_ciga`
- `s_ihd_incidence_n`
- `s_i6069_ldl`
- `s_kpi_stemi`
- `s_stroke_admit_death62`
- `s_stroke_admit_death63`
- `s_i2025_ciga`
- `s_kpi_stemi_death`
- `s_hepatitis_b_death`
- `s_new_hep_b`
- `s_hepatitis_c_ca`
- `s_hepatitis_c_cir`
- `s_hepatitis_b_drug`
- `s_colon_screen_w`
- `s_colon_screen`
- `s_cervix_screen_n66`
- `s_hepatitis_b_cir`
- `s_death28th`
- `s_child_hear`
- `s_smiv_visit_diag`
- `s_retention_rate`
- `s_mental_group`
- `s_f20_5y`
- `s_psych_sleep_day`
- `s_smiv3`
- `s_fx_smiv2`
- `s_mental_f90_w`
- `s_mental506_group`
- `s_mental_f20_w`
- `s_f20visit6mr`
- `s_smiv11`
- `s_f20visit6m`
- `s_mental_f84_w`
- `s_smiv_classify`
- `s_r506_mental17_2`
- `s_r506_mental18_2`
- `s_r506_mental2_2`
- `s_adhd_comorbidities`
- `s_kpi_dental57`
- `s_kpi_dental4`
- `s_kpi_dental13`
- `s_kpi_dental20`
- `s_kpi_dental25`
- `s_kpi_dental31`
- `s_kpi_dental34`
- `s_kpi_dental47`

## หมายเหตุ / ข้อจำกัด

- การสำรวจเป็นแบบ read-only ทั้งหมด (`find`, `aggregate`, `list_indexes`, `estimated_document_count`)
- `estimated_document_count` เป็นค่าประมาณ; จำนวนแถวต่อปีมาจาก aggregation
- ฟิลด์ตัวอย่างอ่านจากเอกสารแรกของ collection เท่านั้น (อาจไม่ครบทุกแถว)
- แดชบอร์ดไม่มีสิทธิ์สร้าง index — ข้อเสนอต้องส่งให้ฝ่ายข้อมูลเป็นผู้ดำเนินการ
- ตารางที่ใช้ร่วมหลายรายงานแต่มี `id` ชุดเดียว: ข้อมูลใน collection เป็นของรายงานเดียว รายงานที่เหลือจะแสดง "ไม่มีข้อมูลแยก" จนกว่าฝ่ายข้อมูลจะแยก collection หรือเพิ่มฟิลด์ระบุรายงาน (ดู `s_epi_complete` ที่มี 4 id = แยกได้)
