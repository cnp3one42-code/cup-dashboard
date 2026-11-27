# -*- coding: utf-8 -*-
"""Report schema loading + validation (PRD §6.2, §6.4).

Canonical source: `config/schemas/<main-category>.json`, each file holds
`{"schemaVersion": 1, "mainCategory": "...", "reports": [{schema}, ...]}`.

The loader is in-memory; `reload()` re-reads the files on demand (M3 adds the
admin endpoint + audit). Validation is computed lazily per report and cached
until the next reload.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import db
from .config import settings
from .formula import parse_safe

DIRECTIONS = {"higher_better", "lower_better", "neutral"}
KPI_UNITS = {"count", "%", "per100k", "ratio"}
AGGREGATES = {"sum"}
SAMPLE_DOCS = 50


@dataclass(frozen=True)
class Entry:
    report_key: str
    schema: dict[str, Any]
    file: str
    main_category: str


_lock = threading.Lock()
_entries: dict[str, Entry] = {}
_file_errors: list[dict[str, str]] = []
_catalog: dict[str, dict[str, Any]] | None = None
_validation_cache: dict[str, dict[str, Any]] = {}
_collection_names: set[str] | None = None
_names_probed = False
_fields_cache: dict[str, tuple[bool, set[str] | None]] = {}
_years_cache: dict[str, dict[str, int] | None] = {}
_loaded = False


# --------------------------------------------------------------------------- #
# loading
# --------------------------------------------------------------------------- #
def _read_file(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def reload() -> dict[str, Any]:
    """Re-read every schema file. Returns a summary (used by admin reload later)."""
    global _entries, _file_errors, _loaded
    entries: dict[str, Entry] = {}
    errors: list[dict[str, str]] = []
    schemas_dir = settings.config_dir / "schemas"

    for path in sorted(schemas_dir.glob("*.json")):
        try:
            doc = _read_file(path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append({"file": path.name, "message": f"อ่านไฟล์ไม่ได้: {exc}"})
            continue
        if not isinstance(doc, dict) or not isinstance(doc.get("reports"), list):
            errors.append({"file": path.name, "message": "ต้องมี {schemaVersion, mainCategory, reports[]}"})
            continue
        main_category = str(doc.get("mainCategory") or "")
        for index, schema in enumerate(doc["reports"]):
            if not isinstance(schema, dict):
                errors.append({"file": path.name, "message": f"reports[{index}] ไม่ใช่ object"})
                continue
            key = schema.get("reportKey")
            if not isinstance(key, str) or not key:
                errors.append({"file": path.name, "message": f"reports[{index}] ไม่มี reportKey"})
                continue
            if key in entries:
                errors.append(
                    {"file": path.name, "message": f"reportKey '{key}' ซ้ำ (มีอยู่ใน {entries[key].file})"}
                )
                continue
            entries[key] = Entry(key, schema, path.name, main_category)

    with _lock:
        _entries = entries
        _file_errors = errors
        _validation_cache.clear()
        _loaded = True
    return {"reports": len(entries), "files": len(list(schemas_dir.glob("*.json"))), "errors": errors}


def _ensure_loaded() -> None:
    if not _loaded:
        reload()


def file_errors() -> list[dict[str, str]]:
    _ensure_loaded()
    return list(_file_errors)


def get_entry(report_key: str) -> Entry | None:
    _ensure_loaded()
    return _entries.get(report_key)


def all_entries() -> dict[str, Entry]:
    _ensure_loaded()
    return dict(_entries)


# --------------------------------------------------------------------------- #
# catalog
# --------------------------------------------------------------------------- #
def catalog_index() -> dict[str, dict[str, Any]]:
    """reportKey -> {main, sub, name, table, reportId, catId}"""
    global _catalog
    if _catalog is None:
        index: dict[str, dict[str, Any]] = {}
        for main_node in settings.catalog.get("menu", []):
            main = main_node.get("main", "")
            for sub_node in main_node.get("subs", []):
                sub = sub_node.get("sub", "")
                for report in sub_node.get("reports", []):
                    key = report.get("reportKey")
                    if key:
                        index[key] = {
                            "main": main,
                            "sub": sub,
                            "name": report.get("nameTh", ""),
                            "table": report.get("table", ""),
                            "reportId": report.get("reportId", ""),
                            "catId": report.get("catId", ""),
                        }
        _catalog = index
    return _catalog


# --------------------------------------------------------------------------- #
# DB probes (read-only, cached)
# --------------------------------------------------------------------------- #
def _names() -> set[str] | None:
    global _collection_names, _names_probed
    if not _names_probed:
        _names_probed = True
        try:
            _collection_names = set(db.get_db().list_collection_names())
        except Exception:  # noqa: BLE001 - DB unreachable: validation degrades to "unchecked"
            _collection_names = None
    return _collection_names


def collection_fields(table: str) -> tuple[bool | None, set[str] | None]:
    """(table_exists, union_of_sampled_field_names). None = could not check."""
    cached = _fields_cache.get(table)
    if cached is not None:
        return cached
    names = _names()
    if names is None:
        return None, None
    if table not in names:
        _fields_cache[table] = (False, None)
        return False, None
    try:
        fields: set[str] = set()
        for doc in db.get_db()[table].find({}, {"_id": 0}).limit(SAMPLE_DOCS):
            fields.update(doc.keys())
    except Exception:  # noqa: BLE001
        return None, None
    _fields_cache[table] = (True, fields)
    return True, fields


def years_coverage(table: str) -> dict[str, int] | None:
    if table in _years_cache:
        return _years_cache[table]
    try:
        rows = db.get_db()[table].aggregate([{"$group": {"_id": "$b_year", "count": {"$sum": 1}}}])
        counts = {str(row["_id"]): int(row.get("count", 0)) for row in rows if row.get("_id") is not None}
    except Exception:  # noqa: BLE001
        return None
    _years_cache[table] = counts
    return counts


# --------------------------------------------------------------------------- #
# schema helpers used by the KPI engine
# --------------------------------------------------------------------------- #
def schema_fields(schema: dict[str, Any]) -> tuple[list[str], list[str], dict[str, tuple[list[str], list[str]]]]:
    """(numerator fields, denominator fields, period -> (num fields, den fields))."""
    periods: dict[str, tuple[list[str], list[str]]] = {}
    num_fields: list[str] = []
    den_fields: list[str] = []
    for period in schema.get("periods") or []:
        pid = str(period.get("id") or "")
        pnum = [str(f) for f in period.get("numerator") or []]
        pden = [str(f) for f in period.get("denominator") or []]
        if pid:
            periods[pid] = (pnum, pden)
        num_fields.extend(pnum)
        den_fields.extend(pden)

    explicit_num = (schema.get("numerator") or {}).get("fields")
    explicit_den = (schema.get("denominator") or {}).get("fields")
    if explicit_num:
        num_fields = [str(f) for f in explicit_num]
    if explicit_den:
        den_fields = [str(f) for f in explicit_den]

    def uniq(values: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for v in values:
            if v not in seen:
                seen.add(v)
                out.append(v)
        return out

    return uniq(num_fields), uniq(den_fields), periods


def dimensions(schema: dict[str, Any]) -> dict[str, str]:
    dims = schema.get("dimensions") or {}
    return {
        "unit": str(dims.get("unit") or "hospcode"),
        "year": str(dims.get("year") or "b_year"),
        "area": str(dims.get("area") or ""),
        "date": str(dims.get("date") or ""),
    }


# --------------------------------------------------------------------------- #
# validation (PRD §6.4)
# --------------------------------------------------------------------------- #
def _err(errors: list[dict[str, str]], field: str, message: str) -> None:
    errors.append({"field": field, "message": message})


def validate(report_key: str) -> dict[str, Any] | None:
    entry = get_entry(report_key)
    if entry is None:
        return None
    cached = _validation_cache.get(report_key)
    if cached is not None:
        return cached
    result = _validate(entry)
    _validation_cache[report_key] = result
    return result


def _validate(entry: Entry) -> dict[str, Any]:
    schema = entry.schema
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    catalog = catalog_index().get(entry.report_key)

    if catalog is None:
        _err(errors, "reportKey", f"ไม่พบ reportKey '{entry.report_key}' ใน config/catalog.json")
    if not isinstance(schema.get("schemaVersion"), int):
        _err(errors, "schemaVersion", "ต้องเป็นจำนวนเต็ม")

    table = schema.get("table")
    if not isinstance(table, str) or not table:
        _err(errors, "table", "ต้องระบุชื่อ collection")
        table = ""
    elif catalog is not None and catalog.get("table") != table:
        _err(errors, "table", f"ไม่ตรงกับ catalog (คาด '{catalog.get('table')}' แต่พบ '{table}')")

    table_exists: bool | None = None
    fields: set[str] | None = None
    if table:
        table_exists, fields = collection_fields(table)
        if table_exists is False:
            _err(errors, "table", f"ไม่พบ collection '{table}' ในฐานข้อมูล")
        elif table_exists is None:
            warnings.append({"field": "table", "message": "ตรวจกับฐานข้อมูลไม่ได้ — ข้ามการตรวจฟิลด์"})

    # ---- dimensions ----
    dims = dimensions(schema)
    referenced: list[tuple[str, str]] = []
    for name in ("unit", "year", "area", "date"):
        value = dims.get(name) or ""
        if value:
            referenced.append((value, f"dimensions.{name}"))
    if not dims.get("unit"):
        _err(errors, "dimensions.unit", "ต้องระบุฟิลด์หน่วยบริการ")

    # ---- periods ----
    period_ids: set[str] = set()
    periods = schema.get("periods") or []
    if not isinstance(periods, list):
        _err(errors, "periods", "ต้องเป็น array")
        periods = []
    for index, period in enumerate(periods):
        if not isinstance(period, dict):
            _err(errors, f"periods[{index}]", "ต้องเป็น object")
            continue
        pid = period.get("id")
        if not isinstance(pid, str) or not pid:
            _err(errors, f"periods[{index}].id", "ต้องเป็นข้อความไม่ว่าง")
            continue
        if pid in period_ids:
            _err(errors, f"periods[{index}].id", f"id '{pid}' ซ้ำ")
        period_ids.add(pid)
        num = period.get("numerator")
        den = period.get("denominator")
        if not isinstance(num, list) or not num:
            _err(errors, f"periods[{index}].numerator", "ต้องเป็น array ของชื่อฟิลด์ (ห้ามว่าง)")
            num = []
        if not isinstance(den, list):
            _err(errors, f"periods[{index}].denominator", "ต้องเป็น array ของชื่อฟิลด์")
            den = []
        for pos, field in enumerate(num):
            if not isinstance(field, str) or not field:
                _err(errors, f"periods[{index}].numerator[{pos}]", "ชื่อฟิลด์ไม่ถูกต้อง")
            else:
                referenced.append((field, f"periods[{index}].numerator"))
        for pos, field in enumerate(den):
            if not isinstance(field, str) or not field:
                _err(errors, f"periods[{index}].denominator[{pos}]", "ชื่อฟิลด์ไม่ถูกต้อง")
            else:
                referenced.append((field, f"periods[{index}].denominator"))

    # ---- numerator / denominator blocks ----
    for block_name in ("numerator", "denominator"):
        block = schema.get(block_name) or {}
        if not isinstance(block, dict):
            _err(errors, block_name, "ต้องเป็น object")
            continue
        aggregate = block.get("aggregate", "sum")
        if aggregate not in AGGREGATES:
            _err(errors, f"{block_name}.aggregate", f"ต้องเป็นหนึ่งใน {sorted(AGGREGATES)}")
        explicit = block.get("fields")
        if explicit is not None:
            if not isinstance(explicit, list) or not explicit:
                _err(errors, f"{block_name}.fields", "ต้องเป็น array ที่ไม่ว่าง")
            else:
                for pos, field in enumerate(explicit):
                    if not isinstance(field, str) or not field:
                        _err(errors, f"{block_name}.fields[{pos}]", "ชื่อฟิลด์ไม่ถูกต้อง")
                    else:
                        referenced.append((field, f"{block_name}.fields"))

    num_fields, den_fields, _ = schema_fields(schema)
    if not num_fields:
        _err(errors, "periods", "ไม่มีฟิลด์ตัวตั้ง (numerator) ทั้งใน periods และ numerator.fields")

    # ---- rowFilter ----
    row_filter = schema.get("rowFilter") or []
    if not isinstance(row_filter, list):
        _err(errors, "rowFilter", "ต้องเป็น array")
        row_filter = []
    for index, rule in enumerate(row_filter):
        if not isinstance(rule, dict):
            _err(errors, f"rowFilter[{index}]", "ต้องเป็น object")
            continue
        field = rule.get("field")
        op = rule.get("op", "eq")
        if not isinstance(field, str) or not field:
            _err(errors, f"rowFilter[{index}].field", "ต้องระบุชื่อฟิลด์")
        else:
            referenced.append((field, f"rowFilter[{index}].field"))
        if op not in {"eq", "ne", "in", "gt", "gte", "lt", "lte"}:
            _err(errors, f"rowFilter[{index}].op", f"ตัวดำเนินการ '{op}' ไม่รองรับ")
        if op == "in" and not isinstance(rule.get("value"), list):
            _err(errors, f"rowFilter[{index}].value", "op=in ต้องเป็น array")

    # ---- kpis ----
    kpis = schema.get("kpis")
    if not isinstance(kpis, list) or not kpis:
        _err(errors, "kpis", "ต้องมีอย่างน้อย 1 KPI")
        kpis = []
    kpi_ids: set[str] = set()
    for index, kpi in enumerate(kpis):
        if not isinstance(kpi, dict):
            _err(errors, f"kpis[{index}]", "ต้องเป็น object")
            continue
        kid = kpi.get("id")
        if not isinstance(kid, str) or not kid:
            _err(errors, f"kpis[{index}].id", "ต้องเป็นข้อความไม่ว่าง")
        elif kid in kpi_ids:
            _err(errors, f"kpis[{index}].id", f"id '{kid}' ซ้ำ")
        else:
            kpi_ids.add(kid)

        direction = kpi.get("direction", "neutral")
        if direction not in DIRECTIONS:
            _err(errors, f"kpis[{index}].direction", f"ต้องเป็นหนึ่งใน {sorted(DIRECTIONS)}")

        unit = kpi.get("unit", "count")
        if unit not in KPI_UNITS:
            _err(errors, f"kpis[{index}].unit", f"ต้องเป็นหนึ่งใน {sorted(KPI_UNITS)}")

        decimals = kpi.get("decimals", 0)
        if not isinstance(decimals, int) or isinstance(decimals, bool) or not 0 <= decimals <= 4:
            _err(errors, f"kpis[{index}].decimals", "ต้องเป็นจำนวนเต็ม 0–4")

        target = kpi.get("target")
        if target is not None and (isinstance(target, bool) or not isinstance(target, (int, float))):
            _err(errors, f"kpis[{index}].target", "ต้องเป็นตัวเลขหรือ null")

        expr = kpi.get("expr")
        if not isinstance(expr, str) or not expr:
            _err(errors, f"kpis[{index}].expr", "ต้องระบุสูตร")
        else:
            _, formula_error = parse_safe(expr)
            if formula_error:
                _err(errors, f"kpis[{index}].expr", formula_error)
            if "den" in expr:
                has_den = bool(den_fields) or (schema.get("denominator") or {}).get("aggregate")
                if not has_den:
                    warnings.append(
                        {"field": f"kpis[{index}].expr", "message": "สูตรอ้าง den แต่ schema ไม่ได้กำหนดตัวหาร"}
                    )

    primary = schema.get("primaryKpi")
    if not isinstance(primary, str) or not primary:
        _err(errors, "primaryKpi", "ต้องระบุ primaryKpi")
    elif primary not in kpi_ids:
        _err(errors, "primaryKpi", f"'{primary}' ไม่มีอยู่ใน kpis[]")

    # ---- field existence ----
    fields_checked = False
    if fields is not None:
        fields_checked = True
        missing: dict[str, list[str]] = {}
        for field, source in referenced:
            if field not in fields:
                missing.setdefault(field, []).append(source)
        for field, sources in sorted(missing.items()):
            _err(errors, field, f"ไม่พบฟิลด์นี้ใน collection (อ้างจาก: {', '.join(sorted(set(sources)))})")

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "tableExists": table_exists,
        "fieldsChecked": fields_checked,
        "referencedFields": sorted({f for f, _ in referenced}),
    }


# --------------------------------------------------------------------------- #
# public describe (used by GET /api/reports/{key})
# --------------------------------------------------------------------------- #
def describe(report_key: str) -> dict[str, Any] | None:
    entry = get_entry(report_key)
    if entry is None:
        return None
    validation = validate(report_key) or {}
    catalog = catalog_index().get(report_key)
    table = str(entry.schema.get("table") or "")
    years = years_coverage(table) if table else None
    return {
        "reportKey": report_key,
        "file": entry.file,
        "menu": catalog
        or {"main": entry.main_category, "sub": "", "name": "", "table": table, "reportId": "", "catId": ""},
        "schema": entry.schema,
        "validation": validation,
        "coverage": {
            "hasDataForYear": {year: True for year in (years or {})},
            "rowsByYear": years,
        },
    }


def summary() -> dict[str, Any]:
    _ensure_loaded()
    results = [validate(key) or {"ok": False, "errors": [{"field": "-", "message": "unknown"}]} for key in _entries]
    return {
        "configured": len(_entries),
        "valid": sum(1 for r in results if r.get("ok")),
        "invalid": sum(1 for r in results if not r.get("ok")),
        "reports": [
            {"reportKey": key, "table": entry.schema.get("table", ""), "ok": (validate(key) or {}).get("ok", False)}
            for key, entry in sorted(_entries.items())
        ],
        "fileErrors": _file_errors,
    }
