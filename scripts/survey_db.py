#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only survey of the MongoDB data behind the dashboard.

Outputs:
- tmp/survey.json  (full machine-readable result)
- docs/SURVEY.md   (human summary)

Never writes to the data database. The connection string is read from the
environment or .env and is never printed.
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from pymongo import MongoClient
from pymongo.errors import PyMongoError
from pymongo.uri_parser import parse_uri

ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "config" / "catalog.json"
UNITS_PATH = ROOT / "config" / "units.json"
ENV_PATH = ROOT / ".env"
OUT_JSON = ROOT / "tmp" / "survey.json"
OUT_MD = ROOT / "docs" / "SURVEY.md"

DISCRIMINATOR_CANDIDATES = [
    "report_id", "reportid", "report", "rpt_id", "rptid",
    "diag", "diagcode", "diag_code", "diagnosis", "icd", "icd10",
    "disease", "diseasecode", "disease_code", "cause", "topic",
]
INDEX_RECOMMENDED = [("b_year", 1), ("hospcode", 1)]


def load_env() -> None:
    if not ENV_PATH.exists():
        return
    for raw in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def catalog_tables(catalog: dict) -> list[dict]:
    rows = []
    for main_node in catalog["menu"]:
        for sub_node in main_node["subs"]:
            for rep in sub_node["reports"]:
                rows.append(
                    {
                        "reportKey": rep["reportKey"],
                        "table": rep["table"],
                        "main": main_node["main"],
                        "sub": sub_node["sub"],
                        "nameTh": rep["nameTh"],
                    }
                )
    return rows


def index_key(index: dict) -> list[tuple]:
    key = index.get("key", {})
    if isinstance(key, dict):
        return [(k, int(v)) for k, v in key.items()]
    return [(k, int(v)) for k, v in key]


def has_recommended_index(indexes: list[dict]) -> bool:
    want = INDEX_RECOMMENDED
    for idx in indexes:
        key = index_key(idx)
        for i in range(len(key) - len(want) + 1):
            if key[i:i + len(want)] == want:
                return True
    return False


def year_counts(collection, timeout_ms: int = 5000) -> dict:
    pipeline = [{"$group": {"_id": "$b_year", "n": {"$sum": 1}}}, {"$sort": {"n": -1}}]
    try:
        return {str(row["_id"]): row["n"] for row in collection.aggregate(pipeline, maxTimeMS=timeout_ms)}
    except PyMongoError as exc:
        return {"__error__": type(exc).__name__}


def sum_fields(collection, match: dict, fields: list[str], timeout_ms: int = 10000) -> dict:
    sums = {f: {"$sum": {"$ifNull": [f"${f}", 0]}} for f in fields}
    pipeline = [{"$match": match}, {"$group": {"_id": None, "rows": {"$sum": 1}, **sums}}]
    try:
        docs = list(collection.aggregate(pipeline, maxTimeMS=timeout_ms))
    except PyMongoError as exc:
        return {"__error__": type(exc).__name__}
    if not docs:
        return {"rows": 0, **{f: 0 for f in fields}}
    return docs[0]


def main() -> int:
    load_env()
    uri = os.environ.get("MONGO_URI", "").strip()
    if not uri:
        print("MONGO_URI is not set (env or .env)", file=sys.stderr)
        return 2

    catalog = load_catalog()
    units = json.loads(UNITS_PATH.read_text(encoding="utf-8"))["units"]
    reports = catalog_tables(catalog)
    usage = Counter(r["table"] for r in reports)
    unique_tables = list(dict.fromkeys(r["table"] for r in reports))

    try:
        parts = parse_uri(uri)
        dbname = parts.get("database") or "data_cup_li"
    except Exception:
        dbname = "data_cup_li"

    client = MongoClient(uri, serverSelectionTimeoutMS=8000, appname="cup-dashboard-survey")
    try:
        server_info = client.server_info()
    except PyMongoError as exc:
        print(f"cannot connect to MongoDB ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 3

    db = client[dbname]
    try:
        existing = set(db.list_collection_names())
    except PyMongoError as exc:
        print(f"cannot list collections ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 4

    collections_info: dict[str, dict] = {}
    shared_tables = []
    index_ok = 0
    index_missing = []

    for table in unique_tables:
        exists = table in existing
        info = {
            "exists": exists,
            "reportsUsingTable": usage[table],
            "estimatedDocs": None,
            "byYear": None,
            "sampleFields": [],
            "indexes": [],
            "hasRecommendedIndex": None,
            "idDistinct": None,
            "discriminatorCandidates": {},
            "discriminatorFound": False,
        }
        if exists:
            coll = db[table]
            try:
                info["estimatedDocs"] = coll.estimated_document_count(maxTimeMS=5000)
            except PyMongoError:
                info["estimatedDocs"] = None
            info["byYear"] = year_counts(coll)
            try:
                info["idDistinct"] = len(coll.distinct("id", maxTimeMS=5000))
            except Exception:  # noqa: BLE001
                info["idDistinct"] = None
            try:
                sample = coll.find_one({}, max_time_ms=5000)
            except PyMongoError:
                sample = None
            if sample:
                info["sampleFields"] = sorted(k for k in sample.keys())
                lowered = {str(k).lower(): k for k in sample.keys()}
                for cand in DISCRIMINATOR_CANDIDATES:
                    if cand in lowered:
                        field = lowered[cand]
                        info["discriminatorCandidates"][field] = safe_repr(sample.get(field))
                info["discriminatorFound"] = bool(info["discriminatorCandidates"])
            try:
                info["indexes"] = list(coll.list_indexes())
            except PyMongoError:
                info["indexes"] = []
            info["hasRecommendedIndex"] = has_recommended_index(info["indexes"])
            if info["hasRecommendedIndex"]:
                index_ok += 1
            else:
                index_missing.append(table)
            if usage[table] > 1:
                shared_tables.append(
                    {
                        "table": table,
                        "reportsUsingTable": usage[table],
                        "exists": True,
                        "idDistinct": info["idDistinct"],
                        "discriminatorCandidates": info["discriminatorCandidates"],
                        "discriminatorFound": info["discriminatorFound"],
                        "sampleFields": info["sampleFields"],
                    }
                )
        else:
            if usage[table] > 1:
                shared_tables.append(
                    {
                        "table": table,
                        "reportsUsingTable": usage[table],
                        "exists": False,
                        "idDistinct": None,
                        "discriminatorCandidates": {},
                        "discriminatorFound": False,
                        "sampleFields": [],
                    }
                )
        collections_info[table] = info

    colon_fields = [f"fitposq{i}" for i in range(1, 5)] + [f"fitnegq{i}" for i in range(1, 5)]
    colon_check = {}
    if "s_colon_screen_w" in existing:
        coll = db["s_colon_screen_w"]
        for year in ("2569", "2570"):
            raw = sum_fields(coll, {"b_year": {"$in": [year, int(year)]}}, colon_fields)
            if "__error__" not in raw:
                colon_check[year] = {
                    "rows": raw.get("rows", 0),
                    "fitpos": sum(raw.get(f, 0) for f in colon_fields[:4]),
                    "fitneg": sum(raw.get(f, 0) for f in colon_fields[4:]),
                }
            else:
                colon_check[year] = raw

    present = [t for t in unique_tables if t in existing]
    missing = [t for t in unique_tables if t not in existing]

    shared_existing = [s for s in shared_tables if s["exists"]]
    shared_multi = [s for s in shared_existing if (s.get("idDistinct") or 0) > 1]
    shared_single = [s for s in shared_existing if (s.get("idDistinct") or 0) <= 1]
    diagcode_tables = [t for t, v in collections_info.items() if v.get("discriminatorFound")]
    with_2569 = sum(
        1 for v in collections_info.values()
        if v.get("exists") and isinstance(v.get("byYear"), dict) and "2569" in v["byYear"]
    )
    max_docs = max(((v.get("estimatedDocs") or 0) for v in collections_info.values()), default=0)

    result = {
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "database": dbname,
        "serverVersion": server_info.get("version"),
        "catalog": catalog.get("counts", {}),
        "units": len(units),
        "coverage": {
            "tablesInCatalog": len(unique_tables),
            "tablesInDb": len(present),
            "tablesMissing": len(missing),
        },
        "findings": {
            "collectionsWith2569": with_2569,
            "maxDocsPerCollection": max_docs,
            "sharedExisting": len(shared_existing),
            "sharedWithMultipleIds": [
                {"table": s["table"], "reportsUsingTable": s["reportsUsingTable"], "idDistinct": s["idDistinct"]}
                for s in shared_multi
            ],
            "sharedWithSingleId": [
                {"table": s["table"], "reportsUsingTable": s["reportsUsingTable"]}
                for s in shared_single
            ],
            "sharedMissingTables": len(shared_tables) - len(shared_existing),
            "diagcodeTables": diagcode_tables,
        },
        "collections": collections_info,
        "sharedTables": sorted(shared_tables, key=lambda x: (-x["reportsUsingTable"], x["table"])),
        "colonCheck": colon_check,
        "indexSummary": {
            "collectionsWithRecommendedIndex": index_ok,
            "collectionsMissingRecommendedIndex": len(index_missing),
            "missingFirst50": index_missing[:50],
            "recommendedIndex": "{ b_year: 1, hospcode: 1 }",
        },
        "missingTables": missing,
        "presentTables": present,
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_MD.write_text(render_markdown(result), encoding="utf-8")

    print("serverVersion:", result["serverVersion"])
    print("coverage:", json.dumps(result["coverage"], ensure_ascii=False))
    print("colonCheck:", json.dumps(colon_check, ensure_ascii=False))
    print("wrote", OUT_JSON.relative_to(ROOT))
    print("wrote", OUT_MD.relative_to(ROOT))
    return 0


def safe_repr(value) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def render_markdown(result: dict) -> str:
    lines = []
    add = lines.append
    add("# DB Survey — CUP Dashboard")
    add("")
    add(f"Generated: {result['generatedAt']}")
    add(f"Database: `{result['database']}` · MongoDB {result['serverVersion']}")
    add("")
    findings = result["findings"]
    add("## ข้อค้นพบสำคัญ")
    add("")
    add(f"- ตารางที่มีข้อมูลใน DB: **{result['coverage']['tablesInDb']} / {result['coverage']['tablesInCatalog']}** "
        f"(ยังไม่มี: {result['coverage']['tablesMissing']})")
    add(f"- collections ที่มีข้อมูลปี 2569: **{findings['collectionsWith2569']}**")
    add(f"- จำนวนเอกสารสูงสุดต่อ collection: **{findings['maxDocsPerCollection']}** (ข้อมูลเล็กมาก — aggregation เร็ว)")
    add(f"- shared tables ที่มีใน DB: **{findings['sharedExisting']}** · แยกข้อมูลได้ (id หลายชุด): "
        f"**{len(findings['sharedWithMultipleIds'])}** · แยกไม่ได้ (id เดียว): **{len(findings['sharedWithSingleId'])}** · "
        f"ยังไม่มีใน DB: **{findings['sharedMissingTables']}**")
    if findings["sharedWithMultipleIds"]:
        detail = ", ".join(f"`{x['table']}` ({x['idDistinct']} ids)" for x in findings["sharedWithMultipleIds"])
        add(f"  - แยกได้: {detail}")
    if findings["diagcodeTables"]:
        add(f"- collections ที่มีฟิลด์ `diagcode` (ใช้เป็น rowFilter ได้): {', '.join('`' + t + '`' for t in findings['diagcodeTables'])}")
    add("")
    add("## Coverage")
    add("")
    add("| รายการ | ค่า |")
    add("|---|---|")
    add(f"| ตารางใน catalog | {result['coverage']['tablesInCatalog']} |")
    add(f"| มีอยู่ใน DB | {result['coverage']['tablesInDb']} |")
    add(f"| ไม่มีใน DB | {result['coverage']['tablesMissing']} |")
    add(f"| หน่วยบริการ | {result['units']} |")
    add("")
    add("## ตรวจสอบตารางต้นแบบ `s_colon_screen_w`")
    add("")
    add("| ปีงบ | แถว | FIT+ | FIT− |")
    add("|---|---|---|---|")
    for year, data in result["colonCheck"].items():
        if "__error__" in data:
            add(f"| {year} | error {data['__error__']} | – | – |")
        else:
            add(f"| {year} | {data['rows']} | {data['fitpos']} | {data['fitneg']} |")
    add("")
    add("## ตารางที่ถูกใช้หลายรายงาน (shared tables)")
    add("")
    add("| ตาราง | จำนวนรายงาน | มีใน DB | id distinct | พบตัวแยกข้อมูล | ฟิลด์ที่พบ |")
    add("|---|---|---|---|---|---|")
    for row in result["sharedTables"]:
        found = "ใช่" if row["discriminatorFound"] else "ไม่พบ"
        fields = ", ".join(row["discriminatorCandidates"].keys()) or "–"
        ids = "–" if not row["exists"] else ("?" if row.get("idDistinct") is None else str(row["idDistinct"]))
        add(f"| `{row['table']}` | {row['reportsUsingTable']} | {'ใช่' if row['exists'] else 'ไม่'} | {ids} | {found} | {fields} |")
    add("")
    add("## Index")
    add("")
    summary = result["indexSummary"]
    add(f"- มี index ที่ครอบ `{summary['recommendedIndex']}`: **{summary['collectionsWithRecommendedIndex']}** collections")
    add(f"- ยังขาด: **{summary['collectionsMissingRecommendedIndex']}** collections")
    if summary["missingFirst50"]:
        add("")
        add("รายการแรกที่ยังขาด (สูงสุด 50):")
        add("")
        for table in summary["missingFirst50"]:
            add(f"- `{table}`")
    add("")
    add("## หมายเหตุ / ข้อจำกัด")
    add("")
    add("- การสำรวจเป็นแบบ read-only ทั้งหมด (`find`, `aggregate`, `list_indexes`, `estimated_document_count`)")
    add("- `estimated_document_count` เป็นค่าประมาณ; จำนวนแถวต่อปีมาจาก aggregation")
    add("- ฟิลด์ตัวอย่างอ่านจากเอกสารแรกของ collection เท่านั้น (อาจไม่ครบทุกแถว)")
    add("- แดชบอร์ดไม่มีสิทธิ์สร้าง index — ข้อเสนอต้องส่งให้ฝ่ายข้อมูลเป็นผู้ดำเนินการ")
    add("- ตารางที่ใช้ร่วมหลายรายงานแต่มี `id` ชุดเดียว: ข้อมูลใน collection เป็นของรายงานเดียว "
        "รายงานที่เหลือจะแสดง \"ไม่มีข้อมูลแยก\" จนกว่าฝ่ายข้อมูลจะแยก collection หรือเพิ่มฟิลด์ระบุรายงาน "
        "(ดู `s_epi_complete` ที่มี 4 id = แยกได้)")
    add("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
