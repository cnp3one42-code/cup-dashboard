#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export MongoDB collections to CSV files (read-only).

Output (default):
    exports/cup_data_csv_<timestamp>/
        data/<collection>.csv
        manifest.csv
        README.txt
    exports/cup_data_csv_<timestamp>.zip

CSV is UTF-8 with BOM so Excel opens Thai text correctly.
Nested values are stored as JSON strings; ObjectId/dates are stringified.
"""

from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from bson import Binary, Decimal128, ObjectId
from pymongo import MongoClient
from pymongo.uri_parser import parse_uri

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
CATALOG_PATH = ROOT / "config" / "catalog.json"

csv.field_size_limit(1024 * 1024 * 100)


def load_env() -> None:
    if not ENV_PATH.exists():
        return
    for raw in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def to_cell(value):
    if value is None:
        return ""
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, Decimal128):
        return str(value)
    if isinstance(value, Binary):
        return base64.b64encode(value).decode("ascii")
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return value


def catalog_tables() -> set[str]:
    if not CATALOG_PATH.exists():
        return set()
    data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return {r["table"] for m in data["menu"] for s in m["subs"] for r in s["reports"]}


def write_collection_csv(coll, target: Path) -> tuple[int, int, list[str]]:
    docs = list(coll.find({}))
    headers: list[str] = []
    seen: set[str] = set()
    for doc in docs:
        for key in doc.keys():
            if key not in seen:
                seen.add(key)
                headers.append(key)

    with target.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        if headers:
            writer.writerow(headers)
        for doc in docs:
            writer.writerow([to_cell(doc.get(key)) for key in headers])
    return len(docs), target.stat().st_size, headers


def write_readme(out_dir: Path, stats: list[dict], db_name: str) -> None:
    total_docs = sum(s["docs"] for s in stats)
    total_bytes = sum(s["bytes"] for s in stats)
    lines = [
        "CUP Dashboard — MongoDB CSV export",
        "=" * 44,
        f"Database : {db_name}",
        f"Exported : {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"Collections : {len(stats)}",
        f"Documents   : {total_docs:,}",
        f"CSV size    : {total_bytes / 1024 / 1024:.2f} MiB",
        "",
        "ไฟล์ CSV ทุกไฟล์เป็น UTF-8 with BOM (เปิด Excel ภาษาไทยได้ทันที)",
        "1 collection = 1 ไฟล์ ในโฟลเดอร์ data/",
        "",
        "การแปลงค่าที่ควรทราบ:",
        "- _id (ObjectId)  → string",
        "- วันที่ (BSON date) → ISO string เช่น 2026-11-25 04:40:48",
        "- object/array ซ้อน → JSON string ในช่องเดียว",
        "",
        "import กลับเข้า MongoDB:",
        "",
        "Linux / macOS (ต้องมี MongoDB Database Tools):",
        "  for f in data/*.csv; do",
        '    name=$(basename "$f" .csv)',
        f'    mongoimport --db {db_name} --collection "$name" --type csv --file "$f" --headerline',
        "  done",
        "",
        "Windows PowerShell:",
        "  Get-ChildItem data\\*.csv | ForEach-Object {",
        f'    mongoimport --db {db_name} --collection $_.BaseName --type csv --file $_.FullName --headerline',
        "  }",
        "",
        "หมายเหตุ: _id จะถูก import เป็น string (ไม่ใช่ ObjectId) — แดชบอร์ดไม่พึ่งชนิดของ _id",
        "",
        "คอลัมน์ inCatalog ใน manifest.csv:",
        "  true  = ตารางที่อยู่ในเมนูแดชบอร์ด (1,058 ตารางใน catalog)",
        "  false = collection ภายในของระบบ fetch (_catalog, _crawl_state, ...)",
        "",
        "ข้อมูลนี้เป็นข้อมูลสุขภาพระดับหน่วยบริการ — ควรเก็บในเครื่องที่ควบคุมการเข้าถึง",
    ]
    (out_dir / "README.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Export MongoDB collections to CSV")
    parser.add_argument("--out", default="", help="output directory (default: exports/cup_data_csv_<ts>)")
    parser.add_argument("--catalog-only", action="store_true", help="export only tables present in config/catalog.json")
    parser.add_argument("--no-zip", action="store_true", help="do not create the zip archive")
    args = parser.parse_args()

    load_env()
    uri = os.environ.get("MONGO_URI", "").strip()
    if not uri:
        print("MONGO_URI is not set", file=sys.stderr)
        return 2

    parts = parse_uri(uri)
    db_name = parts.get("database") or "data_cup_li"
    client = MongoClient(uri, serverSelectionTimeoutMS=8000, appname="cup-dashboard-export")
    client.admin.command("ping")
    db = client[db_name]

    names = sorted(db.list_collection_names())
    in_catalog = catalog_tables()
    if args.catalog_only:
        names = [n for n in names if n in in_catalog]

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.out) if args.out else ROOT / "exports" / f"cup_data_csv_{stamp}"
    data_dir = out_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    stats: list[dict] = []
    errors: list[dict] = []
    for index, name in enumerate(names, start=1):
        target = data_dir / f"{name}.csv"
        try:
            docs, size, headers = write_collection_csv(db[name], target)
            stats.append(
                {
                    "collection": name,
                    "docs": docs,
                    "bytes": size,
                    "columns": len(headers),
                    "inCatalog": name in in_catalog,
                }
            )
        except Exception as exc:  # noqa: BLE001
            errors.append({"collection": name, "error": f"{type(exc).__name__}: {exc}"})
        if index % 50 == 0 or index == len(names):
            print(f"[{index}/{len(names)}] {name}")

    with (out_dir / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["collection", "docs", "columns", "bytes", "inCatalog"])
        for row in stats:
            writer.writerow([row["collection"], row["docs"], row["columns"], row["bytes"], str(row["inCatalog"]).lower()])

    write_readme(out_dir, stats, db_name)

    total_docs = sum(s["docs"] for s in stats)
    total_bytes = sum(s["bytes"] for s in stats)
    print(f"collections={len(stats)} docs={total_docs} csv={total_bytes / 1024 / 1024:.2f} MiB errors={len(errors)}")

    zip_path = None
    if not args.no_zip:
        zip_path = out_dir.with_suffix(".zip")
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for path in sorted(out_dir.rglob("*")):
                if path.is_file():
                    zf.write(path, path.relative_to(out_dir))
        print(f"zip={zip_path} ({zip_path.stat().st_size / 1024 / 1024:.2f} MiB)")

    print("out=", out_dir)
    if errors:
        (out_dir / "errors.json").write_text(json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")
        print("errors:", len(errors), "(see errors.json)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
