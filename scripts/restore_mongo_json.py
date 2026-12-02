#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Restore a JSON dump (จาก scripts/dump_mongo_json.py) เข้า MongoDB.

รองรับ 2 โหมด:
  --file <db>.json     ไฟล์เดียวรวมทุก collection (Extended JSON)
  --dir  <folder>      โฟลเดอร์ที่มี data/<collection>.jsonl

ตัวอย่าง:
  python scripts/restore_mongo_json.py --file exports/mongodb_20261202_120000/data_cup_li_2.json --drop
  python scripts/restore_mongo_json.py --dir  exports/mongodb_20261202_120000
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from bson import json_util
from pymongo import MongoClient
from pymongo.uri_parser import parse_uri

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"


def load_env() -> None:
    if not ENV_PATH.exists():
        return
    for raw in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def insert(db, name: str, docs: list[dict], drop: bool, batch: int = 1000) -> int:
    if drop:
        db[name].drop()
    if not docs:
        # collection ว่าง (0 docs) ต้องถูกสร้างด้วย เพื่อให้ tableExists ตรงกับต้นทาง
        if name not in db.list_collection_names():
            db.create_collection(name)
        return 0
    total = 0
    for i in range(0, len(docs), batch):
        chunk = docs[i : i + batch]
        if chunk:
            db[name].insert_many(chunk, ordered=False)
            total += len(chunk)
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description="Restore a JSON dump into MongoDB")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--file", help="single combined JSON file")
    src.add_argument("--dir", help="folder containing data/*.jsonl")
    parser.add_argument("--uri", default="", help="MongoDB URI (default: MONGO_URI from .env)")
    parser.add_argument("--db", default="", help="target database (default: from URI)")
    parser.add_argument("--drop", action="store_true", help="drop each collection before insert")
    args = parser.parse_args()

    load_env()
    uri = (args.uri or os.environ.get("MONGO_URI", "")).strip()
    if not uri:
        print("MONGO_URI is not set (pass --uri)", file=sys.stderr)
        return 2

    default_db = parse_uri(uri).get("database") or "data_cup_li"
    db_name = args.db or default_db
    client = MongoClient(uri, serverSelectionTimeoutMS=8000, appname="cup-dashboard-restore")
    client.admin.command("ping")
    db = client[db_name]
    print(f"target db={db_name} drop={args.drop}")

    total_docs = 0
    if args.file:
        payload = json_util.loads(Path(args.file).read_text(encoding="utf-8"))
        collections = payload.get("collections", {})
        print(f"file={args.file} collections={len(collections)}")
        for idx, (name, docs) in enumerate(sorted(collections.items()), start=1):
            n = insert(db, name, docs, args.drop)
            total_docs += n
            if idx % 50 == 0 or idx == len(collections):
                print(f"  [{idx}/{len(collections)}] {name} (+{n})")
    else:
        data_dir = Path(args.dir) / "data"
        files = sorted(data_dir.glob("*.jsonl"))
        print(f"dir={data_dir} collections={len(files)}")
        for idx, path in enumerate(files, start=1):
            docs = []
            with path.open(encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line:
                        docs.append(json_util.loads(line))
            n = insert(db, path.stem, docs, args.drop)
            total_docs += n
            if idx % 50 == 0 or idx == len(files):
                print(f"  [{idx}/{len(files)}] {path.stem} (+{n})")

    print(f"done. inserted {total_docs} documents across collections")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
