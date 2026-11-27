#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate config/catalog.json + config/units.json from the source CSVs.

Rules (see PRD_DASHBOARD.md §6.5):
- reportKey = "rk-" + sha1(main|sub|thaiName|table)[:12]
- duplicate tuples get -2, -3, ... in CSV order
- re-running preserves previously issued keys (mapped by tuple + occurrence)
- no report names / units are hardcoded here; everything comes from the CSVs
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MASTER_CSV = ROOT / "opendata_master_table.csv"
UNITS_CSV = ROOT / "h_office_cup_li.csv"
CATALOG_JSON = ROOT / "config" / "catalog.json"
UNITS_JSON = ROOT / "config" / "units.json"

MAIN_COL = "หมวดหมู่หลัก"
SUB_COL = "หมวดหมู่ย่อย"
TABLE_COL = "ชื่อรายงาน (English)"  # this column actually holds the tableName
NAME_TH_COL = "ชื่อรายงาน (ไทย)"
CAT_ID_COL = "cat_id"
REPORT_ID_COL = "report_id"
MAIN_REPORT_ID_COL = "main_report_id"


def sha12(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def read_master() -> list[dict]:
    with MASTER_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in (MAIN_COL, SUB_COL, TABLE_COL, NAME_TH_COL) if c not in reader.fieldnames]
        if missing:
            sys.exit(f"missing columns in {MASTER_CSV.name}: {missing}")
        return list(reader)


def read_units() -> list[dict]:
    with UNITS_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    units = []
    for r in rows:
        hospcode = (r.get("hospcode") or "").strip()
        name = (r.get("name") or "").strip()
        if hospcode:
            units.append({"hospcode": hospcode, "name": name})
    return units


def load_previous_keys() -> dict[tuple, str]:
    """tuple(main, sub, nameTh, table, occurrence) -> reportKey"""
    if not CATALOG_JSON.exists():
        return {}
    data = json.loads(CATALOG_JSON.read_text(encoding="utf-8"))
    prev: dict[tuple, str] = {}
    for main_node in data.get("menu", []):
        main = main_node.get("main", "")
        for sub_node in main_node.get("subs", []):
            sub = sub_node.get("sub", "")
            occ: Counter = Counter()
            for rep in sub_node.get("reports", []):
                tup = (main, sub, rep.get("nameTh", ""), rep.get("table", ""))
                occ[tup] += 1
                prev[tup + (occ[tup],)] = rep.get("reportKey", "")
    return prev


def main() -> None:
    master = read_master()
    units = read_units()
    previous = load_previous_keys()

    used_keys: set[str] = set()
    occurrences: Counter = Counter()
    menu: list[dict] = []
    main_index: dict[str, dict] = {}
    sub_index: dict[tuple, dict] = {}

    for row in master:
        main = (row.get(MAIN_COL) or "").strip()
        sub = (row.get(SUB_COL) or "").strip()
        name_th = (row.get(NAME_TH_COL) or "").strip()
        table = (row.get(TABLE_COL) or "").strip()
        if not (main and sub and name_th and table):
            sys.exit(f"row with empty required field: {row}")

        tup = (main, sub, name_th, table)
        occurrences[tup] += 1
        occ = occurrences[tup]

        key = previous.get(tup + (occ,), "")
        if not key:
            base = "rk-" + sha12("|".join(tup))
            key = base
            suffix = 2
            while key in used_keys:
                key = f"{base}-{suffix}"
                suffix += 1

        used_keys.add(key)

        main_node = main_index.get(main)
        if main_node is None:
            main_node = {"main": main, "subs": []}
            main_index[main] = main_node
            menu.append(main_node)

        sub_node = sub_index.get((main, sub))
        if sub_node is None:
            sub_node = {"sub": sub, "reports": []}
            sub_index[(main, sub)] = sub_node
            main_node["subs"].append(sub_node)

        sub_node["reports"].append(
            {
                "reportKey": key,
                "table": table,
                "nameTh": name_th,
                "nameEn": table,
                "reportId": (row.get(REPORT_ID_COL) or "").strip(),
                "catId": (row.get(CAT_ID_COL) or "").strip(),
                "mainReportId": (row.get(MAIN_REPORT_ID_COL) or "").strip(),
            }
        )

    counts = {
        "rows": len(master),
        "reports": len(used_keys),
        "mainCategories": len(menu),
        "subCategories": len(sub_index),
        "uniqueTables": len({r["table"] for node in menu for s in node["subs"] for r in s["reports"]}),
        "units": len(units),
    }

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    catalog = {
        "version": 1,
        "generatedAt": now,
        "source": {"master": MASTER_CSV.name, "units": UNITS_CSV.name},
        "counts": counts,
        "menu": menu,
    }
    units_doc = {
        "version": 1,
        "generatedAt": now,
        "source": UNITS_CSV.name,
        "count": len(units),
        "units": units,
    }

    CATALOG_JSON.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    UNITS_JSON.write_text(json.dumps(units_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("wrote", CATALOG_JSON.relative_to(ROOT))
    print("wrote", UNITS_JSON.relative_to(ROOT))
    print("counts:", json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
