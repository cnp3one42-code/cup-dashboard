#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate config/schemas/*.json for every report in config/catalog.json.

Sources (in priority order):
  1. opendata_dashboard_schemas.json — column metadata exported from the source DB
  2. a sample of documents in MongoDB (field names only), used to confirm which
     columns actually exist so validate() passes

KPI rules — deliberately conservative, no guessing:
  R1  `result` + `target`            -> rate = num / den * 100      (unit %)
  R2  `<base>pos<n>` + `<base>neg<n>`-> rate = num/(num+den)*100    (unit %)
  R3  everything else                -> count = num                 (unit count)

A percentage KPI is only emitted when a real numerator/denominator pair was
found; otherwise the report gets a plain count KPI, which cannot produce the
absurd values an invented ratio does.

Periods: quarterly fields (…q1..q4) become periods q1..q4, otherwise one
period covering the whole year.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app import db  # noqa: E402

CATALOG_PATH = ROOT / "config" / "catalog.json"
COLUMNS_PATH = ROOT / "opendata_dashboard_schemas.json"
SCHEMAS_DIR = ROOT / "config" / "schemas"

CATEGORY_FILES = {
    "การเข้าถึงบริการ": "access.json",
    "ข้อมูลตอบสนอง Service Plan": "service-plan.json",
    "ข้อมูลทั่วไป": "general.json",
    "ส่งเสริมป้องกัน": "promotion-prevention.json",
    "สถานะสุขภาพ": "health-status.json",
}

NUMERIC_TYPE = re.compile(r"^(decimal|bigint|int|double|float|numeric|smallint|tinyint|real)", re.I)
NOT_MEASURE = {
    "_id", "id", "hospcode", "areacode", "date_com", "b_year", "__pvcode",
    "region", "chwcode", "province", "provcode", "ampcode", "tamboncode",
}
QUARTER = re.compile(r"^(?P<base>.*?)q(?P<n>[1-4])$", re.I)
POS = re.compile(r"^(?P<pre>.*?)pos(?P<post>.*)$", re.I)
NEG = re.compile(r"^(?P<pre>.*?)neg(?P<post>.*)$", re.I)


# --------------------------------------------------------------------------- #
# field discovery
# --------------------------------------------------------------------------- #
def mongo_fields() -> dict[str, set[str]]:
    """table -> union of field names from a small document sample."""
    out: dict[str, set[str]] = {}
    database = db.get_db()
    try:
        names = set(database.list_collection_names())
    except Exception:  # noqa: BLE001 - DB down: fall back to column metadata only
        return out
    for name in names:
        fields: set[str] = set()
        try:
            for doc in database[name].find({}).limit(30):
                fields.update(doc.keys())
        except Exception:  # noqa: BLE001
            continue
        out[name] = fields
    return out


def column_meta() -> dict[str, list[tuple[str, str]]]:
    """table -> [(column, type)] from the exported source-DB metadata."""
    doc = json.loads(COLUMNS_PATH.read_text(encoding="utf-8"))
    out: dict[str, list[tuple[str, str]]] = {}
    for table, info in (doc.get("schemas") or {}).items():
        cols = [(str(c.get("name")), str(c.get("type") or "")) for c in info.get("columns") or []]
        if cols:
            out[table] = cols
    return out


def measure_fields(table: str, cols: list[tuple[str, str]], live: dict[str, set[str]]) -> list[str]:
    present = live.get(table)
    fields: list[str] = []
    for name, type_ in cols:
        if name.lower() in NOT_MEASURE:
            continue
        if not NUMERIC_TYPE.match(type_):
            continue
        if present is not None and name not in present:
            continue
        fields.append(name)
    return fields


# --------------------------------------------------------------------------- #
# schema construction
# --------------------------------------------------------------------------- #
def build(table: str, cols: list[tuple[str, str]], measures: list[str]) -> tuple[dict, ...]:
    """Return (periods, kpis, primary, rule) for one table."""
    by_lower = {name.lower(): name for name in measures}
    quarter_groups = detect_quarters(measures)

    # ---- R1: result / target ------------------------------------------------
    result = by_lower.get("result")
    target = by_lower.get("target") or next(
        (n for n in measures if n.lower().startswith("target")), None
    )
    if result and target and result != target:
        quarterly = {q: [f for f in fields if f.lower() == f"resultq{q}"] for q, fields in quarter_groups.items()}
        quarterly = {q: f for q, f in quarterly.items() if f}
        if quarterly:
            periods = [
                {"id": f"q{q}", "label": f"ไตรมาส {q}", "numerator": quarterly[q], "denominator": [target]}
                for q in sorted(quarterly)
            ]
        else:
            periods = [{"id": "all", "label": "ทั้งปี", "numerator": [result], "denominator": [target]}]
        kpis = [
            {"id": "rate", "label": "ร้อยละของเป้าหมาย", "expr": "num / den * 100", "unit": "%",
             "decimals": 1, "direction": "higher_better", "target": 100},
            {"id": "result", "label": "ผลงาน (ตัวตั้ง)", "expr": "num", "unit": "count",
             "decimals": 0, "direction": "higher_better"},
            {"id": "target", "label": "เป้าหมาย (ตัวหาร)", "expr": "den", "unit": "count",
             "decimals": 0, "direction": "neutral"},
        ]
        return periods, kpis, "rate", f"result/{target}"

    # ---- R2: pos / neg pairs -----------------------------------------------
    pairs = pair_pos_neg(measures)
    if pairs:
        periods = []
        for suffix in sorted(pairs, key=lambda s: (s != "", s)):
            positive, negative = pairs[suffix]
            periods.append(
                {
                    "id": f"q{suffix}" if suffix.isdigit() else (suffix or "all"),
                    "label": f"ไตรมาส {suffix}" if suffix.isdigit() else "ทั้งปี",
                    "numerator": positive,
                    "denominator": negative,
                }
            )
        kpis = [
            {"id": "rate", "label": "ร้อยละ (ตัวตั้ง ÷ รวม)", "expr": "num / (num + den) * 100",
             "unit": "%", "decimals": 1, "direction": "higher_better", "target": None},
            {"id": "tested", "label": "รวมทั้งหมด (ตัวตั้ง + ตัวหาร)", "expr": "num + den",
             "unit": "count", "decimals": 0, "direction": "neutral"},
        ]
        return periods, kpis, "rate", "pos/neg"

    # ---- R3: counts only ---------------------------------------------------
    # ใช้ 'ตระกูล' คอลัมน์เดียว (ยอดรวม) ไม่บวกทุกคอลัมน์ เพราะตารางมักมีทั้ง
    # ยอดรวมและคอลัมน์แจกแจง (mg + mg1..mg12) ซึ่งบวกกันจะซ้ำซ้อน
    fields = count_family(measures)
    if not quarter_groups:
        periods = [{"id": "all", "label": "ทั้งปี", "numerator": fields, "denominator": []}]
    else:
        periods = [
            {"id": f"q{q}", "label": f"ไตรมาส {q}", "numerator": fields, "denominator": []}
            for q, fields in sorted(quarter_groups.items())
        ]
    kpis = [
        {"id": "total", "label": "จำนวนรวม", "expr": "num", "unit": "count",
         "decimals": 0, "direction": "neutral"},
    ]
    return periods, kpis, "total", "count"


def detect_quarters(measures: list[str]) -> dict[str, list[str]]:
    """{quarter: [fields]} when at least 2 quarters share a base name."""
    groups: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for name in measures:
        m = QUARTER.match(name)
        if not m:
            continue
        base = m.group("base").lower()
        groups[base][m.group("n")].append(name)
    out: dict[str, list[str]] = defaultdict(list)
    for base, per_q in groups.items():
        if len(per_q) < 2:  # a lone "…q1" is not a quarter series
            continue
        for q, fields in per_q.items():
            out[q].extend(fields)
    return dict(out)


def pair_pos_neg(measures: list[str]) -> dict[str, tuple[list[str], list[str]]]:
    """{(suffix): ([pos fields], [neg fields])} for base names that have both."""
    lower = {name.lower(): name for name in measures}
    pairs: dict[str, tuple[list[str], list[str]]] = {}
    for name in measures:
        mp = POS.match(name)
        if not mp:
            continue
        mirrored = f"{mp.group('pre')}neg{mp.group('post')}"
        actual_neg = lower.get(mirrored.lower())
        if not actual_neg:
            continue
        suffix = re.sub(r"^[a-z_]*", "", mp.group("post").lower()) or ""
        positive, negative = pairs.setdefault(suffix, ([], []))
        positive.append(name)
        negative.append(actual_neg)
    return {s: v for s, v in pairs.items() if v[0] and v[1]}


def dimension_block(cols_names: set[str]) -> dict[str, str]:
    return {
        "unit": "hospcode",
        "year": "b_year" if "b_year" in cols_names else "b_year",
        "area": "areacode" if "areacode" in cols_names else "",
        "date": "date_com" if "date_com" in cols_names else "",
    }


# --------------------------------------------------------------------------- #
# plausibility guard
# --------------------------------------------------------------------------- #
RATE_LIMIT = 300.0   # % — above this a percentage KPI is implausible
RATIO_LIMIT = 10_000.0  # % — above this even a ratio is implausible (scale mismatch)


def count_family(measures: list[str]) -> list[str]:
    """เลือก 'ตระกูล' คอลัมน์เดียวที่แทนยอดรวมจริง (กันการบวกคอลัมน์ที่ซ้ำกัน).

    ตัวอย่างที่ต้องกัน: s_ddd5 มี `mg` (ยอดรวม) + `mg1..mg12` (รายเดือน)
    ถ้าบวกทั้งหมดจะได้ประมาณสองเท่าของความจริง
    """
    families = [
        r"^total(_|$|\d)",
        r"^sum(_|$|\d)",
        r"^(cnt|count)(_|$|\d)",
        r"^qty(_|$|\d)",
        r"^num(_|$|\d)",
    ]
    for pattern in families:
        fam = [m for m in measures if re.match(pattern, m, re.I) and not QUARTER.match(m)]
        if fam:
            return fam
    plain = [m for m in measures if not QUARTER.match(m)]
    return plain[:1] if plain else measures[:1]


def count_schema(measures: list[str]) -> tuple[list, list, str, str]:
    fields = count_family(measures)
    periods = [{"id": "all", "label": "ทั้งปี", "numerator": fields, "denominator": []}]
    kpis = [
        {"id": "total", "label": "จำนวนรวม", "expr": "num", "unit": "count",
         "decimals": 0, "direction": "neutral"},
    ]
    return periods, kpis, "total", "count"


def pooled_ratio(table: str, num_fields: list[str], den_fields: list[str]) -> float | None:
    """Highest pooled num/den (%) across the most recent years with data."""
    try:
        collection = db.get_db()[table]
        years = sorted(
            {y for y in collection.distinct("b_year") if y is not None},
            key=lambda y: int(y) if str(y).isdigit() else 0,
        )[-3:]
        if not years:
            return None

        def total(fields: list[str], year) -> int:
            if not fields:
                return 0
            sums = {f"f_{f}": {"$sum": {"$convert": {"input": f"${f}", "to": "long", "onError": 0, "onNull": 0}}}
                    for f in fields}
            rows = list(collection.aggregate(
                [{"$match": {"b_year": {"$in": [year, str(year)]}}}, {"$group": {"_id": None, **sums}}]
            ))
            if not rows:
                return 0
            return sum(int(rows[0].get(k) or 0) for k in sums)

        best: float | None = None
        for year in years:
            num, den = total(num_fields, year), total(den_fields, year)
            if den <= 0:
                continue
            value = num / den * 100
            best = value if best is None else max(best, value)
        return best
    except Exception:  # noqa: BLE001 - DB hiccup: leave the rule as-is
        return None


def to_ratio(kpis: list[dict]) -> list[dict]:
    """Rewrite the rate KPI as a plain ratio (num ÷ den) — for indicators whose
    target is a per-capita figure, not a percentage."""
    out = []
    for kpi in kpis:
        if kpi["id"] == "rate":
            out.append({**kpi, "label": "อัตราส่วน (ตัวตั้ง ÷ ตัวหาร)", "expr": "num / den",
                        "unit": "ratio", "decimals": 2, "direction": "neutral", "target": None})
        else:
            out.append(kpi)
    return out


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main() -> None:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    columns = column_meta()
    live = mongo_fields()

    by_category: dict[str, list[dict]] = defaultdict(list)
    skipped: list[str] = []
    rules = defaultdict(int)
    generated = 0

    for main_node in catalog.get("menu", []):
        main = main_node.get("main", "")
        for sub_node in main_node.get("subs", []):
            sub = sub_node.get("sub", "")
            for rep in sub_node.get("reports", []):
                key = rep.get("reportKey") or ""
                table = (rep.get("table") or "").strip()
                if not key or not table:
                    skipped.append(f"{key or '?'}: ไม่มี reportKey/table")
                    continue

                cols = columns.get(table)
                if cols is None:
                    # no metadata: derive from a live document sample
                    names = sorted(live.get(table, set()))
                    cols = [(n, "int") for n in names]
                if not cols:
                    skipped.append(f"{key} ({table}): ไม่พบคอลัมน์")
                    continue

                measures = measure_fields(table, cols, live)
                if not measures:
                    skipped.append(f"{key} ({table}): ไม่มีฟิลด์ตัวเลข")
                    continue

                periods, kpis, primary, rule = build(table, cols, measures)
                if not periods or not any(p["numerator"] for p in periods):
                    skipped.append(f"{key} ({table}): สร้าง periods ไม่ได้")
                    continue

                # การ์ดกัน: ถ้าอัตราที่ได้เกินเพดาน แปลว่าจับคู่ num/den ผิดรุ่นข้อมูล
                if primary == "rate":
                    num_fields = sorted({f for p in periods for f in p["numerator"]})
                    den_fields = sorted({f for p in periods for f in p["denominator"]})
                    ratio = pooled_ratio(table, num_fields, den_fields)
                    if ratio is not None and ratio > RATE_LIMIT:
                        if ratio <= RATIO_LIMIT:
                            kpis = to_ratio(kpis)
                            rule = f"ratio({ratio:.0f}% -> num/den)"
                        else:
                            periods, kpis, primary, rule = count_schema(measures)
                            rule = f"count(fallback {ratio:.0f}%)"

                names = {c[0] for c in cols}
                by_category[main].append(
                    {
                        "schemaVersion": 1,
                        "reportKey": key,
                        "table": table,
                        "menu": {"main": main, "sub": sub, "name": rep.get("nameTh", "")},
                        "rowFilter": [],
                        "dimensions": dimension_block(names),
                        "periods": periods,
                        "numerator": {"aggregate": "sum"},
                        "denominator": {"aggregate": "sum"},
                        "kpis": kpis,
                        "primaryKpi": primary,
                        "notes": f"auto-generated · rule={rule} · {len(measures)} measure field(s)",
                    }
                )
                rules[rule] += 1
                generated += 1

    SCHEMAS_DIR.mkdir(parents=True, exist_ok=True)
    written: dict[str, int] = {}
    for category, filename in CATEGORY_FILES.items():
        reports = by_category.get(category, [])
        doc = {"schemaVersion": 1, "mainCategory": category, "reports": reports}
        (SCHEMAS_DIR / filename).write_text(
            json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        written[filename] = len(reports)

    print("เขียนไฟล์ schema:")
    for filename, count in written.items():
        print(f"  {filename:28} {count:5} reports")
    print(f"\nรวม {generated} reports · กติกา KPI: {dict(rules)}")
    if skipped:
        print(f"\nข้าม {len(skipped)} reports:")
        for line in skipped[:20]:
            print("  -", line)
        if len(skipped) > 20:
            print(f"  ... และอีก {len(skipped) - 20}")


if __name__ == "__main__":
    main()
