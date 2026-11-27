# Installation & Testing — CUP Dashboard

> **เวอร์ชัน:** 0.3.1 (M0)
> **ขอบเขตเอกสาร:** วิธีติดตั้งและทดสอบบน
> 1. เครื่องพัฒนา Windows (เครื่องนี้)
> 2. Linux แบบ non-container (Debian 13 / Trixie) + nginx + systemd
>
> Docker เป็นทางเลือก — ดูภาคผนวกท้ายไฟล์

---

## 0. ภาพรวมสถาปัตยกรรม

```
Browser
  │  https://erp-leehospital.moph.go.th/cupli-dashboard/
  ▼
nginx (sub-path /cupli-dashboard)
  │  proxy_pass (คง prefix)
  ▼
FastAPI + uvicorn  (127.0.0.1:8010)
  ├─ /cupli-dashboard/api/*   → API
  ├─ /cupli-dashboard/*       → static (frontend/dist)
  └─ MongoDB (read-only): data_cup_li
```

| ค่า | ค่าเริ่มต้น |
|---|---|
| Base path | `/cupli-dashboard` (`APP_BASE_PATH`) |
| Backend port | `8010` (แนะนำ; เปลี่ยนได้) |
| Frontend dev port | `5173` |
| Python | 3.11+ (แนะนำ 3.12) |
| Node | 20+ (แนะนำ 22) |
| MongoDB | ต้องเข้าถึงได้จากเครื่องที่รัน backend |

> M0 ยังไม่มีระบบ login — `AUTH_ENABLED` เป็นคีย์สำรองไว้สำหรับ M4

---

## 1. ทดสอบบนเครื่องนี้ (Windows)

### 1.1 ตรวจสอบของที่ติดตั้งแล้ว

```bat
python --version
node -v
npm -v
git --version
```

เครื่องนี้มี: Python 3.11.9 · Node v24 · npm 11 · uv 0.12 · Git 2.53

### 1.2 ตั้งค่า `.env`

ไฟล์ `.env` มีอยู่แล้ว (ถูก ignore โดย git) — เติมคีย์เหล่านี้:

```dotenv
APP_BASE_PATH=/cupli-dashboard
AUTH_ENABLED=false
MONGO_NETWORK=mongodb_trixie
```

> `MONGO_URI` ใช้ค่าที่ทดสอบแล้วว่าเชื่อมได้ (survey ผ่าน) — ไม่ต้องแก้
> ห้าม commit `.env`; ไฟล์ตัวอย่างอยู่ที่ `.env.example`

### 1.3 ติดตั้ง backend

ถ้ามี `.venv` อยู่แล้ว ข้ามได้; ถ้าเริ่มใหม่:

```bat
cd /d D:\home\github\cup-dashboard
uv venv .venv
uv pip install --python .venv\Scripts\python.exe -r backend\requirements.txt
```

หรือใช้ `python -m venv` + `pip` แทน `uv` ก็ได้

### 1.4 รัน backend

```bat
cd /d D:\home\github\cup-dashboard
set APP_BASE_PATH=/cupli-dashboard
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8010
```

> ใช้ **PowerShell**? แทน `set` ด้วย `$env:APP_BASE_PATH='/cupli-dashboard'`
> (และ `$env:VITE_BASE_PATH='/cupli-dashboard'` ตอน build/dev)

เปิดเบราว์เซอร์:
- Health: <http://127.0.0.1:8010/cupli-dashboard/api/health>
- API docs: <http://127.0.0.1:8010/cupli-dashboard/api/docs>

### 1.5 ทดสอบ API

```bat
curl -s http://127.0.0.1:8010/cupli-dashboard/api/health
curl -s http://127.0.0.1:8010/cupli-dashboard/api/meta
curl -s -o nul -w "%{http_code}\n" http://127.0.0.1:8010/cupli-dashboard/api/catalog
```

ผลที่ต้องได้:
- `health` → `"status":"ok"` และ `"db":"ok"`
- `meta` → 7 ปี · 15 หน่วย · `totalReports: 1101` · `tablesInDb: 613`
- `catalog` → HTTP 200

> ถ้าเรียก `/api/health` (ไม่มี prefix) ต้องได้ **404** — ยืนยันว่า base path ทำงาน

### 1.6 ทดสอบ UI แบบ production (แนะนำ)

build frontend ด้วย base path เดียวกับ backend:

```bat
cd /d D:\home\github\cup-dashboard\frontend
set VITE_BASE_PATH=/cupli-dashboard
npm install
npm run build
```

แล้วเปิด (หรือรีสตาร์ท backend ถ้ารันอยู่):

```
http://127.0.0.1:8010/cupli-dashboard/
```

ต้องเห็นการ์ด 4 ใบ + รายชื่อ 15 หน่วย

> ถ้า build ด้วย base `/` แล้วเปิดใต้ `/cupli-dashboard/` asset จะ 404

### 1.7 ทดสอบ frontend dev server (ทางเลือก)

เปิด terminal ที่ 2 (backend ต้องรันอยู่):

```bat
cd /d D:\home\github\cup-dashboard\frontend
set VITE_BASE_PATH=/cupli-dashboard
npm run dev
```

เปิด <http://localhost:5173/cupli-dashboard/>

> dev server proxy `/cupli-dashboard/api` → `http://127.0.0.1:8010`
> (กำหนดใน `frontend/vite.config.ts`)

### 1.8 รัน catalog / survey ใหม่ (เมื่อ CSV หรือ DB เปลี่ยน)

```bat
cd /d D:\home\github\cup-dashboard
.venv\Scripts\python.exe scripts\make_catalog.py
.venv\Scripts\python.exe scripts\survey_db.py
```

- `make_catalog.py` → `config/catalog.json`, `config/units.json`
- `survey_db.py` → `docs/SURVEY.md`, `tmp/survey.json` (read-only)
- `tablesInDb` ใน `/api/meta` อ่านจาก `tmp/survey.json`

### 1.9 หยุด server

กด `Ctrl+C` ใน terminal ที่รัน uvicorn

---

## 2. ติดตั้งบน Linux (non-container, Debian 13)

### 2.1 ติดตั้งแพ็กเกจ

```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip nginx

# Node 22 (Debian repo มักเก่าเกินไปสำหรับ Vite 6)
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs
node -v && npm -v
```

> ถ้าไม่ต้องการ NodeSource ใช้ Node 20+ จากวิธีอื่นได้ (nvm/volta)

### 2.2 สร้าง user และโฟลเดอร์

```bash
sudo useradd -r -m -d /opt/cup-dashboard -s /bin/bash cupdash
sudo -u cupdash git clone https://github.com/cnp3one42-code/cup-dashboard.git /opt/cup-dashboard
cd /opt/cup-dashboard
sudo -u cupdash mkdir -p logs import tmp
```

> ถ้า repo เป็น **private** ต้องใช้ PAT/deploy key สำหรับ clone
> (เช่น `https://<user>:<token>@github.com/...` หรือ SSH key ของ user `cupdash`)

### 2.3 ตั้งค่า `.env`

```bash
sudo -u cupdash cp .env.example .env
sudo -u cupdash nano .env
```

ค่าที่ต้องแก้:

```dotenv
MONGO_URI=mongodb://dashboard_ro:<password>@<mongo-host>:27017/data_cup_li?authSource=admin
APP_BASE_PATH=/cupli-dashboard
AUTH_ENABLED=false
SESSION_SECRET=<random-64-hex>
TZ=Asia/Bangkok
```

**กรณี MongoDB เป็น container บนเครื่องเดียวกันและไม่ได้ publish port 27017:**
non-container app ต้องต่อผ่าน IP ของ container:

```bash
docker ps --format '{{.Names}}' | grep -i mongo
docker inspect <mongo-container> --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}'
# แล้วใช้ IP นั้นใน MONGO_URI
```

ทางเลือกที่เสถียรกว่า: publish เฉพาะ loopback

```yaml
# ใน compose ของ MongoDB
ports:
  - "127.0.0.1:27017:27017"
```

แล้วใช้ `MONGO_URI=...@127.0.0.1:27017/...`

> `.env` ต้องไม่มี `export`, ค่าไม่ควรมีช่องว่าง; ถ้ามีให้ใส่ quote
> ห้าม commit `.env`

### 2.4 สร้าง venv + ติดตั้ง backend

```bash
cd /opt/cup-dashboard
sudo -u cupdash python3 -m venv .venv
sudo -u cupdash .venv/bin/pip install -U pip
sudo -u cupdash .venv/bin/pip install -r backend/requirements.txt
```

### 2.5 build frontend

```bash
cd /opt/cup-dashboard/frontend
sudo -u cupdash npm ci
sudo -u cupdash env VITE_BASE_PATH=/cupli-dashboard npm run build
```

> `frontend/dist` ไม่ได้อยู่ใน git — ต้อง build ทุกเครื่อง

### 2.6 ทดสอบก่อนตั้ง service

```bash
cd /opt/cup-dashboard
sudo -u cupdash env APP_BASE_PATH=/cupli-dashboard \
  .venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8010
```

เปิดอีก terminal:

```bash
curl -s http://127.0.0.1:8010/cupli-dashboard/api/health
curl -s http://127.0.0.1:8010/cupli-dashboard/api/meta | head -c 300
```

### 2.7 ตั้ง systemd

สร้าง `/etc/systemd/system/cup-dashboard.service`:

```ini
[Unit]
Description=CUP Dashboard (FastAPI)
After=network.target

[Service]
Type=simple
User=cupdash
Group=cupdash
WorkingDirectory=/opt/cup-dashboard
EnvironmentFile=/opt/cup-dashboard/.env
Environment=APP_BASE_PATH=/cupli-dashboard
ExecStart=/opt/cup-dashboard/.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8010
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now cup-dashboard
sudo systemctl status cup-dashboard
sudo journalctl -u cup-dashboard -f
```

### 2.8 ตั้ง nginx (sub-path)

เพิ่มใน server block ของ `erp-leehospital.moph.go.th`:

```nginx
location /cupli-dashboard/ {
    # ไม่มี path ต่อท้าย proxy_pass => คง prefix ไว้
    proxy_pass http://127.0.0.1:8010;

    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-Prefix /cupli-dashboard;
    proxy_read_timeout 60s;
}
```

```bash
sudo nginx -t
sudo systemctl reload nginx
```

**ถ้า nginx ของโฮสต์ถูกตั้งให้ strip prefix** (`proxy_pass ...:8010/;`):

```dotenv
APP_BASE_PATH=
```
และ build frontend ด้วย `VITE_BASE_PATH=/` — แต่แบบนี้จะไม่ตรงกับ URL เป้าหมาย จึงแนะนำให้คง prefix

### 2.9 ทดสอบผ่าน public URL

```bash
curl -I https://erp-leehospital.moph.go.th/cupli-dashboard/
curl -s https://erp-leehospital.moph.go.th/cupli-dashboard/api/health
```

### 2.10 อัปเดตเวอร์ชัน

```bash
cd /opt/cup-dashboard
sudo -u cupdash git pull
sudo -u cupdash .venv/bin/pip install -r backend/requirements.txt
cd frontend
sudo -u cupdash npm ci
sudo -u cupdash env VITE_BASE_PATH=/cupli-dashboard npm run build
sudo systemctl restart cup-dashboard
```

### 2.11 สิทธิ์ไฟล์

config ต้องเขียนได้ (สำหรับ admin แก้ schema ใน M3):

```bash
sudo chown -R cupdash:cupdash /opt/cup-dashboard/config \
  /opt/cup-dashboard/logs /opt/cup-dashboard/import /opt/cup-dashboard/tmp
```

### 2.12 Firewall

เปิดเฉพาะ 80/443; พอร์ต 8010 bind ที่ `127.0.0.1` ไม่ต้องเปิด:

```bash
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
```

---

## 3. Checklist หลังติดตั้ง

- [ ] `.env` มีอยู่และไม่ถูก track (`git status` ไม่แสดง)
- [ ] `GET /cupli-dashboard/api/health` → `db: ok`
- [ ] `GET /cupli-dashboard/api/meta` → 15 units, totalReports 1101
- [ ] `GET /cupli-dashboard/api/catalog` → 200, 5 mains / 51 subs
- [ ] เปิด `/cupli-dashboard/` เห็น UI (ไม่ blank, ไม่ 404 asset)
- [ ] `systemctl status cup-dashboard` = active (running)
- [ ] `nginx -t` ผ่าน และ public URL ใช้งานได้
- [ ] restart เครื่องแล้ว service กลับมาเอง (`enable` แล้ว)

---

## 4. Troubleshooting

| อาการ | สาเหตุ | วิธีแก้ |
|---|---|---|
| เปิด `/` แล้ว 404 | ไม่ได้ตั้ง `APP_BASE_PATH` | ตั้งใน `.env` หรือ env ก่อนรัน |
| เปิด `/cupli-dashboard/` แล้ว asset 404 | build frontend ด้วย base ผิด | `VITE_BASE_PATH=/cupli-dashboard npm run build` ใหม่ |
| หน้าเว็บขาว + console 404 `/api/meta` | base path ไม่ตรงกัน | ให้ `VITE_BASE_PATH` = `APP_BASE_PATH` |
| UI ยังฟ้อง 404 หลัง rebuild | browser cache `index.html` เก่า (asset hash เก่าถูกลบ) | `Ctrl+F5` หรือปิดแท็บแล้วเปิดใหม่ |
| `health` ได้ `db: down` | MONGO_URI ผิด/network/auth | ตรวจ host/port/user/`authSource`; ทดสอบด้วย `survey_db.py` |
| `health` ได้ `db: down` บน Linux + Mongo เป็น container | ต่อ `localhost` แต่ port ไม่ได้ publish | ใช้ IP container หรือ publish `127.0.0.1:27017` |
| `tablesInDb: null` | ยังไม่มี `tmp/survey.json` | รัน `scripts/survey_db.py` |
| `Address already in use` | พอร์ต 8010 ซ้ำ | เปลี่ยน `--port` และแก้ proxy ให้ตรง |
| `npm run build` error esbuild | npm ใหม่บล็อก postinstall | `npm install-scripts approve esbuild` หรือ `npm install --ignore-scripts=false` |
| nginx 502 | backend ไม่รัน/พอร์ตผิด | `systemctl status` + `journalctl`; ตรวจ `proxy_pass` |
| dev server โหลด API ไม่ได้ | backend ไม่ได้รันที่ 8010 | รัน backend ก่อน หรือแก้ target ใน `vite.config.ts` |
| ตัวเลขไม่ตรง | ปี/หน่วยที่เลือก | ตรวจ `bYear` และ Overall = 15 หน่วย; colon 2569 ต้องได้ 97/499 |

### คำสั่งตรวจเร็ว (Windows)

```bat
curl -s http://127.0.0.1:8010/cupli-dashboard/api/health
curl -s http://127.0.0.1:8010/cupli-dashboard/api/meta
.venv\Scripts\python.exe scripts\survey_db.py
```

### คำสั่งตรวจเร็ว (Linux)

```bash
curl -s http://127.0.0.1:8010/cupli-dashboard/api/health
sudo journalctl -u cup-dashboard -n 50 --no-pager
```

---

## 5. ภาคผนวก: Docker (ทางเลือก)

บน Linux ที่มี Docker + network `mongodb_trixie`:

```bash
cd /opt/cup-dashboard
cp .env.example .env   # แก้ค่า
docker compose up -d --build
docker compose ps
curl -s http://127.0.0.1:8000/cupli-dashboard/api/health
```

- compose ใช้ `external` network `mongodb_trixie` และ bind-mount `config/logs/import`
- ถ้า nginx อยู่บน host ให้เปิด `ports: 127.0.0.1:8080:8000` ใน compose
- รายละเอียดเต็มอยู่ใน `PRD_DASHBOARD.md` §8

---

## 6. หมายเหตุความปลอดภัย

- ห้าม commit `.env` / ห้ามใส่รหัสผ่านในโค้ด
- ใช้ Mongo user แยก: `dashboard_ro` (read `data_cup_li`) และ `dashboard_audit` (readWrite `dashboard_meta`)
- เปิด TLS ที่ nginx (certbot/ใบรับรองของหน่วยงาน)
- จำกัดพอร์ต backend ให้ bind `127.0.0.1` เท่านั้น
- M4 จะเพิ่ม login (viewer/admin) — ก่อนใช้งานจริงควรเปิด `AUTH_ENABLED=true`

---

## 7. Export ข้อมูลไปเครื่องอื่น (CSV)

สคริปต์อ่านข้อมูลอย่างเดียว แล้วเขียนเป็น CSV 1 ไฟล์ต่อ collection + zip:

```bat
cd /d D:\home\github\cup-dashboard
.venv\Scripts\python.exe scripts\export_csv.py
```

ผลลัพธ์:

```
exports/cup_data_csv_<timestamp>/
├─ data/<collection>.csv     # UTF-8 with BOM (Excel ไทยเปิดได้)
├─ manifest.csv              # collection, docs, columns, bytes, inCatalog
├─ README.txt                # วิธี import กลับ
└─ ...

exports/cup_data_csv_<timestamp>.zip
```

ตัวเลือก:

```bat
:: เฉพาะตารางที่อยู่ในเมนูแดชบอร์ด
.venv\Scripts\python.exe scripts\export_csv.py --catalog-only

:: กำหนดโฟลเดอร์เอง / ไม่ต้อง zip
.venv\Scripts\python.exe scripts\export_csv.py --out D:\cup_export --no-zip
```

Import กลับเข้า MongoDB (จาก `README.txt`):

```bash
# Linux / macOS
for f in data/*.csv; do
  name=$(basename "$f" .csv)
  mongoimport --db data_cup_li --collection "$name" --type csv --file "$f" --headerline
done
```

```powershell
# Windows PowerShell
Get-ChildItem data\*.csv | ForEach-Object {
  mongoimport --db data_cup_li --collection $_.BaseName --type csv --file $_.FullName --headerline
}
```

> `_id` จะถูก import เป็น string · วันที่เป็น ISO string · object/array ถูกเก็บเป็น JSON string
> ข้อมูลเป็นข้อมูลสุขภาพระดับหน่วยบริการ — ควรเก็บในเครื่องที่ควบคุมการเข้าถึง
