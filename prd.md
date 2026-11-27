📘 Product Requirements Document (PRD)
โครงการ: ระบบแดชบอร์ดติดตามผลการดำเนินงานตามตัวชี้วัดสาธารณสุขระดับจังหวัด (Provincial MOPH Health KPI Dashboard)
เวอร์ชันเอกสาร: 3.0 (Detailed Engineering & Architecture Specification)

วันที่จัดทำ: 27 พฤศจิกายน 2569 (2026)

สภาพแวดล้อมการติดตั้ง (Target Host): Physical Server ระบบปฏิบัติการ Linux Debian 13 ("Trixie")

แพลตฟอร์มการรัน (Runtime Platform): Docker Engine & Docker Compose (เชื่อมต่อกับ MongoDB Container เดิมที่มีอยู่บนเครื่อง)

1. บทนำและวัตถุประสงค์โครงการ (Introduction & Objectives)
1.1 ที่มาและวัตถุประสงค์
สำนักงานสาธารณสุขจังหวัดและหน่วยบริการในพื้นที่มีความต้องการใช้ข้อมูล Open Data ของกระทรวงสาธารณสุข (MOPH) เฉพาะภายในจังหวัด เพื่อติดตามความก้าวหน้าของตัวชี้วัด (KPIs) รายปีงบประมาณ ระบบนี้จึงถูกออกแบบมาเพื่อดึงข้อมูลจากฐานข้อมูล MongoDB ที่มีอยู่แล้วบนเซิร์ฟเวอร์ มาประมวลผลและแสดงผลในรูปแบบ Interactive Web Dashboard ที่รวดเร็ว ถูกต้องตามหลักระบาดวิทยา/สถิติสาธารณสุข และดูแลรักษาง่าย
1.2 เป้าหมายทางเทคนิค (Technical Goals & KPIs)
Fast Time-to-Market & Maintainability: ใช้ภาษาและเฟรมเวิร์กที่ทีมพัฒนาคุ้นเคย มีไลบรารีจัดการข้อมูลครบครัน (Python FastAPI หรือ Node.js NestJS)

API Response Time: การดึงข้อมูลสรุประดับจังหวัดและอำเภอ (p95) ต้องใช้เวลาไม่เกิน 300 ms

Resource Control: จำกัดการใช้หน่วยความจำ (RAM) ของ Backend Container ไม่ให้เกิน 256–512 MB เพื่อไม่ให้กระทบการทำงานของ MongoDB เดิมบน Physical Server

Zero External DB Exposure: เชื่อมต่อกับ MongoDB Container เดิมผ่าน Internal Docker Network เท่านั้น โดยไม่เปิดพอร์ต 27017 ออกสู่ Public Network

2. สถาปัตยกรรมระบบและทางเลือกเทคโนโลยี (System Architecture & Tech Stack)
ทีมพัฒนาสามารถเลือกใช้ Backend Stack ใดStack หนึ่งจาก 2 ทางเลือกด้านล่าง (แนะนำ Track A: Python FastAPI หากเน้นการทำ Data Aggregation/Pandas หรือ Track B: Node.js NestJS หากทีมถนัด TypeScript แบบ Full-stack)
2.1 ตารางเปรียบเทียบและกำหนดเทคโนโลยี (Tech Stack Matrix)

 ส่วนประกอบ (Layer)	Track A: Python Stack (แนะนำสำหรับงานข้อมูล)	Track B: Node.js / TypeScript Stack
Backend Framework	FastAPI (Python 3.12+) + Uvicorn / Gunicorn	NestJS หรือ Express.js (Node.js 22 LTS, TypeScript)
MongoDB Async Driver	Motor (Async MongoDB Driver) หรือ Beanie ODM	Mongoose หรือ Official MongoDB Node.js Driver
Data Validation	Pydantic v2 (Built-in ความเร็วสูง เขียนด้วย Rust Core)	Zod หรือ class-validator / class-transformer
Data Export / Utility	csv / pandas / openpyxl (Streaming Export)	fast-csv / exceljs (Node Streams)
Frontend Framework	React 18+ (TypeScript + Vite) หรือ Next.js	React 18+ (TypeScript + Vite) หรือ Next.js
UI & Styling	Tailwind CSS + shadcn/ui (หรือ Ant Design / MUI)	Tailwind CSS + shadcn/ui (หรือ Ant Design / MUI)
Charting Library	Apache ECharts หรือ Recharts	Apache ECharts หรือ Recharts
State & Data Fetching	TanStack Query (React Query v5) + Axios	TanStack Query (React Query v5) + Axios
Container Base Image	python:3.12-slim-trixie (หรือ bookworm)	node:22-bookworm-slim / debian:trixie-slim

 2.2 สถาปัตยกรรมการเชื่อมต่อเครือข่ายบน Debian Trixie (Container Network Topology)
ระบบจะรันอยู่บน Physical Server เดียวกับที่มี MongoDB Container รันอยู่แล้ว โดยแบ่งวงแลนภายใน Docker เป็น 2 วงเพื่อความปลอดภัย (Network Segmentation):
dashboard_internal_net (Bridge Network ใหม่): เชื่อมต่อระหว่าง dashboard-frontend (Nginx + React Static) และ dashboard-backend (FastAPI/Node.js)

existing_mongo_net (External Network เดิมของ MongoDB): นำเฉพาะคอนเทนเนอร์ dashboard-backend เข้าไปเกาะกับวงแลนของ MongoDB เดิม เพื่อให้ Backend เรียกใช้ฐานข้อมูลผ่านชื่อ Container (เช่น mongodb://user:pass@mongo-container:27017) ได้โดยตรง ส่วน dashboard-frontend จะไม่มีสิทธิ์เข้าถึงวงแลนนี้

3. โครงสร้างข้อมูลและตรรกะการคำนวณมาตรฐาน สธ. (Data Model & MOPH Domain Logic)
3.1 โครงสร้างรหัสมาตรฐานพื้นที่และเวลา (MOPH Standard Codes)
ปีงบประมาณ (b_year): เก็บเป็น พ.ศ. 4 หลัก (เช่น "2568", "2569", "2570") โดย 1 ปีงบประมาณเริ่มตั้งแต่ 1 ตุลาคม ของปีก่อนหน้า ถึง 30 กันยายน ของปีงบประมาณนั้น (เช่น ปีงบ 2570 = ต.ค. 2569 – ก.ย. 2570)

ลำดับชั้นพื้นที่ (Area Hierarchy):
จังหวัด (changwat_code): รหัส 2 หลัก (ล็อกค่าเฉพาะจังหวัดของตนเองใน Config)

อำเภอ / คปสอ. (ampur_code): รหัส 4 หลัก (เช่น 5101, 5102)

ตำบล (tambon_code): รหัส 6 หลัก

หน่วยบริการ (hospcode): รหัสสถานบริการ 5 หลัก (หรือ 9 หลักตามมาตรฐานใหม่) เช่น รพศ., รพท., รพช., รพ.สต.

3.2 กฎเหล็กในการคำนวณตัวชี้วัด (KPI Calculation Rules - สำคัญมาก)
ข้อมูลตัวชี้วัดของ MOPH Open Data ทุกตัวจะประกอบด้วยตัวแปรหลัก 2 ตัวคือ target (ตัวส่วน / เป้าหมาย = B) และ result (ตัวตั้ง / ผลงาน = A)
สูตรการคำนวณร้อยละ (Percentage Achievement):
$$\text{Percentage} = \begin{cases} \text{round}\left(\left(\frac{\sum A}{\sum B}\right) \times 100, 2\right) & \text{เมื่อ } \sum B > 0 \\ 0.00 & \text{เมื่อ } \sum B = 0 \end{cases}$$

ข้อห้ามทางสถิติ: ในการคำนวณระดับอำเภอหรือระดับจังหวัด ห้ามนำค่าร้อยละของแต่ละหน่วยบริการมาหาค่าเฉลี่ย (AVG) โดยเด็ดขาด ทีมพัฒนาต้องเขียน MongoDB Aggregation Pipeline ให้ทำ $sum ของฟิลด์ result (A) และ $sum ของฟิลด์ target (B) ก่อนเสมอ แล้วจึงนำมาหารกันในขั้นตอน $project หรือในโค้ด Backend

สูตรการคำนวณจำนวนที่ต้องทำเพิ่มเพื่อให้ผ่านเกณฑ์ (Gap to Target):
กำหนดให้ G คือเกณฑ์เป้าหมายร้อยละของตัวชี้วัดนั้น (เช่น G = 80 สำหรับเกณฑ์ร้อยละ 80):
$$\text{Required } A = \lceil \frac{G \times \sum B}{100} \rceil$$

$$\text{Gap} = \max(0, \text{Required } A - \sum A)$$

(หาก Gap = 0 หมายถึงหน่วยบริการหรืออำเภอนั้นดำเนินการ ผ่านเกณฑ์แล้ว)

3.3 โครงสร้าง Collection และ Indexing ใน MongoDB
ทีมพัฒนาต้องตรวจสอบ Collection เดิมใน MongoDB และสร้าง Index เพิ่มเติมดังนี้ (หากยังไม่มี):
Collection ข้อมูลผลงานตัวชี้วัด (เช่น kpi_reports หรือตามชื่อจริงในระบบเดิม):
ฟิลด์หลักที่ใช้: b_year (String/Int), kpi_id (String), ampur_code (String), tambon_code (String), hospcode (String), target (Number), result (Number), monthly_data (Object/Array รายเดือน ต.ค.-ก.ย.), updated_at (ISODate)

Compound Index บังคับ:

 JavaScript

 db.kpi_reports.createIndex({ "b_year": 1, "kpi_id": 1, "ampur_code": 1, "hospcode": 1 }, { background: true });
db.kpi_reports.createIndex({ "b_year": 1, "ampur_code": 1 }, { background: true });

Collection ข้อมูลอ้างอิงหน่วยบริการและพื้นที่ (master_facilities):
เก็บชื่อเต็มของอำเภอ ตำบล และชื่อหน่วยบริการ (hospcode, hospname, ampur_code, ampur_name, facility_type)

Collection ข้อมูลรายละเอียดตัวชี้วัด (master_kpis):
เก็บ kpi_id, kpi_name, category_id (กลุ่มงาน/คณะกรรมการ), goal_percentage (เกณฑ์ผ่าน เช่น 80.0), operator (>=, <=), unit (หน่วยนับ เช่น ร้อยละ, ต่อแสนประชากร), template_source (รหัสตาราง HDC)

4. ความต้องการด้านฟังก์ชัน (Functional Requirements)
4.1 โมดูลการกรองข้อมูลระดับ Global (Global Context Filter Bar)
FR-01: แถบด้านบนสุดของหน้าเว็บต้องมีตัวเลือกกรองข้อมูลหลักที่ส่งผลต่อทุกส่วนในหน้าจอ ได้แก่:
ปีงบประมาณ (Fiscal Year): ค่าเริ่มต้นเป็นปีงบประมาณปัจจุบัน (คำนวณอัตโนมัติ: หากเดือนปัจจุบัน ≥ ตุลาคม ให้ใช้ปี พ.ศ. ปัจจุบัน + 1)

หมวดหมู่ตัวชี้วัด / กลุ่มวัย (KPI Category): เช่น ทั้งหมด, แม่และเด็ก, วัยเรียน, วัยทำงาน, ผู้สูงอายุ, โรคไม่ติดต่อ (NCDs), ปฐมภูมิ

พื้นที่อำเภอ (District / คปสอ.): เลือกดู "ทั้งจังหวัด" หรือเจาะจงเฉพาะอำเภอ

4.2 โมดูลหน้าภาพรวมจังหวัด (Provincial Executive Summary)
FR-02 (Summary Stat Cards): แสดงการ์ดสรุปภาพรวมด้านบนสุด 4 รายการ:
จำนวนตัวชี้วัดทั้งหมดที่ติดตามในปีงบประมาณนั้น

จำนวนและร้อยละของตัวชี้วัดที่ ผ่านเกณฑ์ระดับจังหวัด (สีเขียว 🟢)

จำนวนและร้อยละของตัวชี้วัดที่ ใกล้ผ่านเกณฑ์ / เฝ้าระวัง (สีเหลือง 🟡 - ห่างจากเกณฑ์ไม่เกิน 5%)

จำนวนและร้อยละของตัวชี้วัดที่ ยังไม่ผ่านเกณฑ์ (สีแดง 🔴)

FR-03 (KPI Grid / List View): แสดงรายการตัวชี้วัดทั้งหมดในรูปแบบการ์ดหรือตารางสรุป โดยแต่ละรายการต้องแสดง: รหัส/ชื่อตัวชี้วัด, เกณฑ์เป้าหมาย, ผลงานระดับจังหวัด ($\sum A / \sum B$), แถบความก้าวหน้า (Progress Bar เปลี่ยนสีตามสถานะ 🟢🟡🔴), และวันที่ประมวลผลข้อมูลล่าสุด (updated_at)

4.3 โมดูลเจาะลึกรายตัวชี้วัดและเปรียบเทียบรายอำเภอ (KPI Drill-down & District Comparison)
เมื่อผู้ใช้คลิกเลือกตัวชี้วัดใดตัวชี้วัดหนึ่ง ระบบจะแสดงหน้าวิเคราะห์เชิงลึกของตัวชี้วัดนั้น:
FR-04 (District Comparison Bar Chart):
แสดงกราฟแท่งเปรียบเทียบค่าร้อยละผลงานของ ทุกอำเภอในจังหวัด เรียงลำดับจากมากไปน้อย (หรือเรียงตามรหัสอำเภอ)

ต้องมี เส้นประแนวนอน (Target Threshold Line) แสดงค่าเกณฑ์เป้าหมาย (เช่น เส้นที่ 80%) เพื่อให้เห็นชัดเจนว่าอำเภอใดพ้นเกณฑ์แล้ว

FR-05 (Monthly Cumulative Trend Chart):
แสดงกราฟเส้นความก้าวหน้าของผลงานสะสมรายเดือนตลอดปีงบประมาณ (ต.ค., พ.ย., ธ.ค., ม.ค., ก.พ., มี.ค., เม.ย., พ.ค., มิ.ย., ก.ค., ส.ค., ก.ย.)

FR-06 (Health Facility Drill-down Table):
ตารางแสดงผลงานแยกรายหน่วยบริการ (รพ. และ รพ.สต.) โดยสามารถคลิกที่แท่งกราฟของอำเภอใน FR-04 เพื่อกรองตารางให้แสดงเฉพาะหน่วยบริการในอำเภอนั้นได้ทันที

คอลัมน์ในตารางต้องประกอบด้วย: รหัสหน่วยบริการ (hospcode), ชื่อหน่วยบริการ, อำเภอ, เป้าหมาย (B), ผลงาน (A), ร้อยละที่ได้, สถานะ (ผ่าน/ไม่ผ่าน), และ จำนวนที่ต้องทำเพิ่ม (Gap)

รองรับการค้นหาชื่อหน่วยบริการ, การเรียงลำดับตามคอลัมน์ (Sorting), และการส่งออกตารางเป็นไฟล์ CSV / Excel (.xlsx)

4.4 โมดูลผู้ดูแลระบบและการจัดการเกณฑ์ (Admin & Configuration - Basic)
FR-07 (Authentication): ระบบ Login สำหรับเจ้าหน้าที่ สสจ./ผู้ดูแลระบบ ด้วย JWT (JSON Web Token) เพื่อเข้าถึงหน้าตั้งค่า (ส่วนหน้าดูแดชบอร์ดทั่วไปสามารถเปิดเป็น Public ภายในองค์กร หรือตั้งค่าให้ต้อง Login ตามนโยบายจังหวัดได้ผ่าน Environment Variable REQUIRE_AUTH_FOR_VIEW=false)

FR-08 (KPI Metadata Management): ผู้ดูแลระบบสามารถแก้ไขชื่อตัวชี้วัด, ปรับเกณฑ์เป้าหมาย (goal_percentage), เปิด/ปิดการแสดงผลตัวชี้วัดบางตัว และกดปุ่มสั่ง Clear Cache ของระบบได้

5. ข้อกำหนด RESTful API และสัญญาการเชื่อมต่อ (API Specification)
ให้ทีม Backend และ Frontend ใช้โครงสร้าง JSON Response มาตรฐานเดียวกันทั้งหมดดังนี้:
5.1 โครงสร้างตาราง API Endpoints

 Method	Endpoint	Query Parameters	คำอธิบายการทำงาน
GET	/api/v1/health	-	ตรวจสอบสถานะ Backend และสั่ง db.command("ping") ไปยัง MongoDB Container
GET	/api/v1/master/filters	-	ดึงรายการปีงบประมาณที่มีข้อมูล, รายชื่ออำเภอในจังหวัด, และหมวดหมู่ตัวชี้วัด (ทำ In-memory Cache 1 ชม.)
GET	/api/v1/kpis/summary	b_year, category, ampur_code (optional)	ดึงภาพรวมตัวชี้วัดทั้งหมดพร้อมคำนวณสถานะ 🟢🟡🔴 และผลรวม $\sum A, \sum B$
GET	/api/v1/kpis/:kpi_id/overview	b_year	ดึงข้อมูลเชิงลึกของตัวชี้วัด 1 ตัว: ภาพรวมจังหวัด, เปรียบเทียบรายอำเภอ (สำหรับวาดกราฟแท่ง), และผลงานรายเดือน 12 เดือน
GET	/api/v1/kpis/:kpi_id/facilities	b_year, ampur_code, search, sort_by, order	ดึงข้อมูลระดับหน่วยบริการ (hospcode) พร้อมคำนวณค่า percentage และ gap_to_target รายแห่ง
GET	/api/v1/kpis/:kpi_id/export	b_year, ampur_code, format=csv|xlsx	ส่งออกข้อมูลระดับหน่วยบริการเป็นไฟล์ CSV หรือ Excel
POST	/api/v1/auth/login	- (Body: username, password)	ยืนยันตัวตนผู้ดูแลระบบและส่งคืน JWT Access Token
PATCH	/api/v1/admin/kpis/:kpi_id	- (Header: Bearer Token)	อัปเดตชื่อตัวชี้วัด เกณฑ์เป้าหมาย หรือสถานะการแสดงผล

 5.2 ตัวอย่างโครงสร้าง JSON Response สำหรับ /api/v1/kpis/:kpi_id/overview

 JSON

 {
  "status": "success",
  "data": {
    "kpi_info": {
      "kpi_id": "MOPH_NCD_001",
      "kpi_name": "ร้อยละของผู้ป่วยเบาหวานที่ควบคุมระดับน้ำตาลได้ดี",
      "category": "NCDs",
      "b_year": "2570",
      "goal_percentage": 80.0,
      "operator": ">=",
      "unit": "ร้อยละ",
      "last_updated": "2026-11-26T23:30:00Z"
    },
    "provincial_summary": {
      "total_target": 45200,
      "total_result": 35256,
      "percentage": 78.0,
      "gap_to_target": 904,
      "status": "WARNING"
    },
    "by_district": [
      {
        "ampur_code": "5101",
        "ampur_name": "เมืองลำพูน",
        "target": 15000,
        "result": 12450,
        "percentage": 83.0,
        "gap_to_target": 0,
        "status": "PASS"
      },
      {
        "ampur_code": "5102",
        "ampur_name": "แม่ทา",
        "target": 5200,
        "result": 3800,
        "percentage": 73.08,
        "gap_to_target": 360,
        "status": "FAIL"
      }
    ],
    "monthly_trend": [
      { "month": "10", "month_label": "ต.ค.", "cumulative_percentage": 12.5 },
      { "month": "11", "month_label": "พ.ย.", "cumulative_percentage": 28.4 }
    ]
  }
}

 5.3 ตัวอย่าง MongoDB Aggregation Pipeline ที่ทีม Backend ต้องใช้
ในการดึงข้อมูลเปรียบเทียบรายอำเภอ (by_district) ทีมพัฒนาต้องใช้ Aggregation Pipeline ลักษณะนี้เพื่อป้องกันปัญหาการเฉลี่ยค่าผิดพลาด:

 JavaScript

 [
  {
    "$match": {
      "b_year": "2570",
      "kpi_id": "MOPH_NCD_001"
    }
  },
  {
    "$group": {
      "_id": "$ampur_code",
      "target": { "$sum": "$target" },
      "result": { "$sum": "$result" },
      "last_updated": { "$max": "$updated_at" }
    }
  },
  {
    "$project": {
      "_id": 0,
      "ampur_code": "$_id",
      "target": 1,
      "result": 1,
      "percentage": {
        "$cond": [
          { "$gt": ["$target", 0] },
          { "$round": [{ "$multiply": [{ "$divide": ["$result", "$target"] }, 100] }, 2] },
          0.0
        ]
      }
    }
  },
  { "$sort": { "ampur_code": 1 } }
]

 6. การออกแบบ Containerization & Deployment บน Debian 13 (Trixie)
ส่วนนี้สำหรับทีม DevOps / System Admin และนักพัฒนาในการจัดเตรียมไฟล์สำหรับ Deploy ลงเซิร์ฟเวอร์จริง
6.1 โครงสร้างโฟลเดอร์ของโปรเจกต์ (Monorepo Directory Structure)

 text

 moph-provincial-dashboard/
├── backend/                  # Source code ของ FastAPI หรือ NestJS
│   ├── app/
│   ├── requirements.txt      # (หรือ package.json)
│   └── Dockerfile            # Dockerfile สำหรับ Backend
├── frontend/                 # Source code ของ React (Vite + TypeScript)
│   ├── src/
│   ├── nginx.conf            # ตั้งค่า Nginx สำหรับทำ SPA Routing และ Proxy /api
│   ├── package.json
│   └── Dockerfile            # Multi-stage Dockerfile (Node build -> Nginx)
├── .env.example              # ตัวอย่างไฟล์ตั้งค่า Environment Variables
└── docker-compose.yml        # ไฟล์หลักสำหรับรันระบบบน Debian Trixie

 6.2 ตัวอย่าง Dockerfile สำหรับ Backend (กรณีเลือก Python FastAPI บน Debian Trixie)

 dockerfile

 FROM python:3.12-slim-bookworm AS base
# หมายเหตุ: สามารถเปลี่ยนเป็น python:3.12-slim-trixie ได้ทันทีตามความพร้อมของ Official Image

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# ติดตั้ง System dependencies พื้นฐานและสร้าง non-root user
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 10001 appuser

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY . .
RUN chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# รันด้วย Uvicorn workers (2-4 workers ตามจำนวน CPU Core)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]

 6.3 ตัวอย่าง docker-compose.yml ที่เชื่อมต่อกับ MongoDB เดิมบนโฮสต์
ไฟล์นี้ออกแบบให้ปลอดภัย จำกัดการใช้ทรัพยากร (Resource Limits) และเชื่อมต่อกับ Network เดิมของ MongoDB:

 yaml

 services:
  dashboard-backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    container_name: moph-dashboard-api
    restart: unless-stopped
    env_file:
      - .env
    environment:
      - TZ=Asia/Bangkok
      # ใช้ชื่อ Container ของ MongoDB เดิมเป็น Hostname ในการเชื่อมต่อ
      - MONGODB_URI=mongodb://${MONGO_USER}:${MONGO_PASS}@${EXISTING_MONGO_CONTAINER_NAME}:27017/${MONGO_DB_NAME}?authSource=${MONGO_AUTH_SOURCE}
      - PROVINCE_CODE=${PROVINCE_CODE}
    networks:
      - dashboard-internal-net
      - existing-mongo-net
    deploy:
      resources:
        limits:
          cpus: '1.0'
          memory: 512M
        reservations:
          memory: 128M
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/api/v1/health"]
      interval: 30s
      timeout: 5s
      retries: 3
    logging:
      driver: "json-file"
      options:
        max-size: "10m"
        max-file: "3"

  dashboard-frontend:
    build:
      context: ./frontend
      dockerfile: Dockerfile
    container_name: moph-dashboard-web
    restart: unless-stopped
    ports:
      # ผูกเฉพาะพอร์ตที่ต้องการเปิดใช้งาน หรือผูกเข้า 127.0.0.1 หากมี Reverse Proxy หลักบนเครื่อง Trixie อยู่แล้ว
      - "${APP_PORT:-8080}:80"
    depends_on:
      dashboard-backend:
        condition: service_healthy
    networks:
      - dashboard-internal-net
    deploy:
      resources:
        limits:
          cpus: '0.50'
          memory: 128M
    logging:
      driver: "json-file"
      options:
        max-size: "10m"
        max-file: "3"

networks:
  # วงแลนภายในสำหรับคุยกันระหว่าง Web UI (Nginx) กับ Backend API
  dashboard-internal-net:
    driver: bridge

  # วงแลนเดิมที่ MongoDB Container รันอยู่แล้วบนเครื่อง Debian Trixie
  existing-mongo-net:
    external: true
    name: ${EXISTING_MONGO_NETWORK_NAME}

 6.4 การตั้งค่า Nginx ภายใน Frontend Container (frontend/nginx.conf)
เพื่อให้ Frontend และ Backend ทำงานภายใต้พอร์ตเดียวกันโดยไม่ติดปัญหา CORS ใน Production ให้ตั้งค่า Nginx ของ Frontend ทำหน้าที่เป็น Reverse Proxy ส่งต่อ /api/ ไปหา dashboard-backend:

 nginx

 server {
    listen 80;
    server_name _;

    # เปิดใช้งาน Gzip Compression เพื่อลดขนาด JSON และ JS bundle
    gzip on;
    gzip_types text/plain text/css application/json application/javascript text/xml;

    # เสิร์ฟไฟล์ React SPA
    location / {
        root /usr/share/nginx/html;
        index index.html;
        try_files $uri $uri/ /index.html;
    }

    # Proxy คำขอ API ทั้งหมดไปยังคอนเทนเนอร์ Backend ผ่าน Docker Internal DNS
    location /api/ {
        proxy_pass http://dashboard-backend:8000/api/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 60s;
    }
}

 7. ความปลอดภัย การดูแลรักษา และข้อควรระวังบน Debian Trixie (Security & Operations)
ขั้นตอนการเตรียมความพร้อมเชื่อมต่อ MongoDB เดิม (Pre-deployment Checklist):
ให้ผู้ดูแลระบบรันคำสั่งตรวจสอบชื่อ Network ของ MongoDB Container เดิมบนเครื่อง Trixie:

 bash

 docker inspect <ชื่อ_container_mongodb_เดิม> --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}'

กรณีที่ MongoDB เดิมรันอยู่บน bridge (Default network): เนื่องจาก Default bridge ของ Docker ไม่รองรับการเรียกชื่อ Container ด้วย DNS (Automatic Service Discovery) ให้ผู้ดูแลระบบสร้าง Network ใหม่และเชื่อม MongoDB เดิมเข้าไปโดยไม่ต้องหยุดการทำงานของฐานข้อมูล:

 bash

 docker network create moph-shared-mongo-net
docker network connect moph-shared-mongo-net <ชื่อ_container_mongodb_เดิม>

 จากนั้นนำชื่อ moph-shared-mongo-net ไปใส่ในตัวแปร EXISTING_MONGO_NETWORK_NAME ในไฟล์ .env

การสร้าง Database User แยกเฉพาะ (Principle of Least Privilege):
แนะนำให้สร้าง User ใหม่ใน MongoDB สำหรับระบบแดชบอร์ดนี้โดยเฉพาะ โดยให้สิทธิ์เป็น read (สำหรับกรณีดึงข้อมูล Open Data อย่างเดียว) หรือ readWrite เฉพาะฐานข้อมูลของแดชบอร์ด ไม่ควรใช้บัญชี root ร่วมกับระบบอื่น

การจัดการ Firewall (UFW บน Debian Trixie):
หากบน Physical Server มีการใช้งาน UFW และมี Reverse Proxy หลัก (เช่น Nginx/Caddy/Traefik ตัวแม่) รันอยู่แล้ว ให้แก้ไข ports ของ dashboard-frontend ใน docker-compose.yml เป็น "127.0.0.1:8080:80" เพื่อป้องกันไม่ให้ Docker ทะลุการตั้งค่าของ UFW ออกสู่ภายนอกโดยตรง

8. แผนการดำเนินงานและเกณฑ์การตรวจรับ (Milestones & Acceptance Criteria)
Milestone 1: Database Inspection & API Contract (สัปดาห์ที่ 1)
สำรวจโครงสร้าง Collection จริงใน MongoDB เดิม, สร้าง Compound Index, และสรุป Schema ของ API ร่วมกันระหว่างทีม Frontend และ Backend

Milestone 2: Backend Development & Unit Testing (สัปดาห์ที่ 2–3)
พัฒนา API ด้วย FastAPI หรือ NestJS, ทดสอบความถูกต้องของสูตรคำนวณร้อยละ ($\sum A / \sum B$) และค่า Gap เทียบกับตารางรายงานมาตรฐานของ HDC

Milestone 3: Frontend Dashboard UI Integration (สัปดาห์ที่ 3–4)
พัฒนาหน้าจอ Executive Summary, กราฟเปรียบเทียบรายอำเภอ, ตารางระดับ รพ.สต. และฟังก์ชัน Export CSV/Excel

Milestone 4: Container Deployment & UAT บน Debian Trixie (สัปดาห์ที่ 5)
Deploy ด้วย Docker Compose เชื่อมต่อกับ MongoDB Container จริง, ทดสอบความเร็วในการโหลดหน้าเว็บ (ต้องเร็วกว่า 1 วินาที) และตรวจรับความถูกต้องของตัวเลขตัวชี้วัด