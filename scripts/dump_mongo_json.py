#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dump MongoDB (read-only) to Extended JSON text files.

Output (default): exports/mongodb_<timestamp>/
    <db>.json               ไฟล์เดียว: ทุก collection รวมกัน (Extended JSON)
    data/<collection>.jsonl 1 เอกสาร/บรรทัด (Extended JSON, newline-delimited)
    manifest.csv            collection / docs / bytes / inCatalog
    README.txt              วิธี restore
และ exports/mongodb_<timestamp>.zip

อ่านเท่านั้น (read-only) — ไม่แก้ไขข้อมูลในต้นทาง
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from bson import json_util
from pymongo import MongoClient
from pymongo.uri_parser import parse_uri

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
CATALOG_PATH = ROOT / "config" / "catalog.json"


def load_env() -> None:
    if not ENV_PATH.exists():
        return
    for raw in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def dumps(doc) -> str:
    # RELAXED Extended JSON: ObjectId -> {"$oid":...}, date -> {"$date":...}, Thai คงเดิม
    return json_util.dumps(doc, ensure_ascii=False)


def catalog_tables() -> set[str]:
    if not CATALOG_PATH.exists():
        return set()
    data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return {r["table"] for m in data["menu"] for s in m["subs"] for r in s["reports"]}


def dump_jsonl(coll, target: Path) -> tuple[int, int]:
    """เขียน 1 collection เป็น newline-delimited JSON. คืน (docs, bytes)."""
    count = 0
    with target.open("w", encoding="utf-8") as fh:
        for doc in coll.find({}):
            fh.write(dumps(doc) + "\n")
            count += 1
    return count, target.stat().st_size


def dump_single_file(db, names: list[str], target: Path) -> int:
    """เขียนทุก collection ลงไฟล์เดียวแบบ stream (ไม่โหลดทั้งหมดเข้า memory)."""
    total = 0
    with target.open("w", encoding="utf-8") as fh:
        fh.write("{\n")
        fh.write(f'  "database": {json.dumps(db.name, ensure_ascii=False)},\n')
        fh.write(f'  "exportedAt": {json.dumps(datetime.now(timezone.utc).isoformat(timespec="seconds"))},\n')
        fh.write('  "format": "Extended JSON (relaxed); one object per collection",\n')
        fh.write('  "collections": {\n')
        for ci, name in enumerate(names):
            if ci:
                fh.write(",\n")
            fh.write(f'    {json.dumps(name, ensure_ascii=False)}: [')
            empty = True
            for doc in db[name].find({}):
                fh.write(("" if empty else ",") + "\n      " + dumps(doc))
                empty = False
                total += 1
            fh.write("]" if empty else "\n    ]")
        fh.write("\n  }\n}\n")
    return total


def write_readme(out_dir: Path, db_name: str, single_name: str, stats: list[dict]) -> None:
    docs = sum(s["docs"] for s in stats)
    lines = [
        "CUP Dashboard — MongoDB JSON export (Extended JSON)",
        "=" * 52,
        f"Database    : {db_name}",
        f"Exported    : {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"Collections : {len(stats)}",
        f"Documents   : {docs:,}",
        "",
        "เนื้อหา:",
        f"  {single_name}                 ทุก collection รวมกันในไฟล์เดียว",
        "  data/<collection>.jsonl       1 เอกสาร/บรรทัด (newline-delimited JSON)",
        "  manifest.csv                  รายชื่อ collection / docs / bytes / inCatalog",
        "",
        "รูปแบบค่า (Extended JSON relaxed):",
        '  ObjectId  -> {"$oid": "..."}',
        '  วันที่      -> {"$date": "2026-11-28T16:22:11.222Z"}',
        "  int/string/null คงเดิม · ข้อความไทยเป็น UTF-8 ไม่ escape",
        "",
        "restore เข้า MongoDB (เครื่อง production):",
        "",
        "A) จากไฟล์เดียว (ต้องมี python + pymongo):",
        f"   python scripts/restore_mongo_json.py --file {single_name} --drop",
        "",
        "B) จากโฟลเดอร์ data/ (ต้องมี MongoDB Database Tools) — cd เข้าโฟลเดอร์นี้ก่อน",
        "   Linux / macOS:",
        "     for f in data/*.jsonl; do",
        '       name=$(basename "$f" .jsonl)',
        f'       mongoimport --db {db_name} --collection "$name" --file "$f"',
        "     done",
        "   Windows PowerShell:",
        "     Get-ChildItem data\\*.jsonl | ForEach-Object {",
        f'       mongoimport --db {db_name} --collection $_.BaseName --file $_.FullName',
        "     }",
        "",
        "ข้อควรระวัง:",
        "  - ค่า _id เดิมถูกคงไว้ (ObjectId) — ระวัง duplicate key ถ้า import ทับของเดิม",
        "    ใช้ --drop (สคริปต์ A) หรือ drop collection ก่อน import ด้วย mongoimport",
        "  - ข้อมูลสุขภาพระดับหน่วยบริการ — เก็บในเครื่องที่ควบคุมการเข้าถึง",
    ]
    (out_dir / "README.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Dump MongoDB collections to Extended JSON")
    parser.add_argument("--out", default="", help="output directory (default: exports/mongodb_<ts>)")
    parser.add_argument("--catalog-only", action="store_true", help="only tables present in config/catalog.json")
    parser.add_argument("--no-zip", action="store_true", help="do not create the zip archive")
    args = parser.parse_args()

    load_env()
    uri = os.environ.get("MONGO_URI", "").strip()
    if not uri:
        print("MONGO_URI is not set", file=sys.stderr)
        return 2

    parts = parse_uri(uri)
    db_name = parts.get("database") or "data_cup_li"
    client = MongoClient(uri, serverSelectionTimeoutMS=8000, appname="cup-dashboard-dump")
    client.admin.command("ping")
    db = client[db_name]

    names = sorted(db.list_collection_names())
    in_catalog = catalog_tables()
    if args.catalog_only:
        names = [n for n in names if n in in_catalog]

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.out) if args.out else ROOT / "exports" / f"mongodb_{stamp}"
    data_dir = out_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    print(f"db={db_name} collections={len(names)} -> {out_dir}")

    stats: list[dict] = []
    errors: list[dict] = []
    for index, name in enumerate(names, start=1):
        try:
            docs, size = dump_jsonl(db[name], data_dir / f"{name}.jsonl")
            stats.append({"collection": name, "docs": docs, "bytes": size, "inCatalog": name in in_catalog})
        except Exception as exc:  # noqa: BLE001
            errors.append({"collection": name, "error": f"{type(exc).__name__}: {exc}"})
        if index % 50 == 0 or index == len(names):
            print(f"[{index}/{len(names)}] {name}")

    single_name = f"{db_name}.json"
    single_docs = dump_single_file(db, [s["collection"] for s in stats], out_dir / single_name)
    single_bytes = (out_dir / single_name).stat().st_size

    with (out_dir / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["collection", "docs", "bytes", "inCatalog"])
        for row in stats:
            writer.writerow([row["collection"], row["docs"], row["bytes"], str(row["inCatalog"]).lower()])

    write_readme(out_dir, db_name, single_name, stats)

    total_docs = sum(s["docs"] for s in stats)
    total_bytes = sum(s["bytes"] for s in stats)
    print(
        f"collections={len(stats)} docs={total_docs} jsonl={total_bytes / 1024 / 1024:.2f} MiB "
        f"single={single_name} ({single_bytes / 1024 / 1024:.2f} MiB, docs={single_docs}) errors={len(errors)}"
    )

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
