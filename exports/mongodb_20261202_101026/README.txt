CUP Dashboard — MongoDB JSON export (Extended JSON)
====================================================
Database    : data_cup_li_2
Exported    : 2026-12-02T03:10:30+00:00
Collections : 931
Documents   : 35,765

เนื้อหา:
  data_cup_li_2.json                 ทุก collection รวมกันในไฟล์เดียว
  data/<collection>.jsonl       1 เอกสาร/บรรทัด (newline-delimited JSON)
  manifest.csv                  รายชื่อ collection / docs / bytes / inCatalog

รูปแบบค่า (Extended JSON relaxed):
  ObjectId  -> {"$oid": "..."}
  วันที่      -> {"$date": "2026-11-28T16:22:11.222Z"}
  int/string/null คงเดิม · ข้อความไทยเป็น UTF-8 ไม่ escape

restore เข้า MongoDB (เครื่อง production):

A) จากไฟล์เดียว (ต้องมี python + pymongo):
   python scripts/restore_mongo_json.py --file data_cup_li_2.json --drop

B) จากโฟลเดอร์ data/ (ต้องมี MongoDB Database Tools) — cd เข้าโฟลเดอร์นี้ก่อน
   Linux / macOS:
     for f in data/*.jsonl; do
       name=$(basename "$f" .jsonl)
       mongoimport --db data_cup_li_2 --collection "$name" --file "$f"
     done
   Windows PowerShell:
     Get-ChildItem data\*.jsonl | ForEach-Object {
       mongoimport --db data_cup_li_2 --collection $_.BaseName --file $_.FullName
     }

ข้อควรระวัง:
  - ค่า _id เดิมถูกคงไว้ (ObjectId) — ระวัง duplicate key ถ้า import ทับของเดิม
    ใช้ --drop (สคริปต์ A) หรือ drop collection ก่อน import ด้วย mongoimport
  - ข้อมูลสุขภาพระดับหน่วยบริการ — เก็บในเครื่องที่ควบคุมการเข้าถึง
