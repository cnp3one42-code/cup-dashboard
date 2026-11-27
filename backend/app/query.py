# -*- coding: utf-8 -*-
"""KPI aggregation engine (PRD §5, §6.3, §7) — aggregation-first.

Flow:
  1. Single Mongo pipeline: `$match` (year-tolerant, scope=15 CUP units, rowFilter)
     -> `$group` by unit, summing each referenced field with safe type coercion
     (fields are mixed int/string across documents -> `$convert` to long).
  2. Python sums the per-field accumulators into numerator/denominator totals
     (per unit, pooled overall, pooled selection, per period).
  3. KPI formulas are evaluated with the whitelist evaluator (no eval).
"""
from __future__ import annotations

import datetime as _dt
import json
from typing import Any

from . import db, schemas
from .config import settings
from .formula import FormulaError, evaluate, parse

SMALL_SAMPLE_THRESHOLD = 30
POOL_MODES = {"pooled", "equal"}

_formula_cache: dict[str, Any] = {}
_units: dict[str, str] | None = None


class QueryError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def units_index() -> dict[str, str]:
    """hospcode -> unit name, from config/units.json (15 CUP units)."""
    global _units
    if _units is None:
        index: dict[str, str] = {}
        try:
            doc = json.loads((settings.config_dir / "units.json").read_text(encoding="utf-8"))
            for unit in doc.get("units", []):
                if unit.get("hospcode"):
                    index[str(unit["hospcode"])] = str(unit.get("name") or "")
        except (OSError, json.JSONDecodeError):
            pass
        _units = index
    return _units


def _sum_expr(field: str) -> dict[str, Any]:
    return {"$sum": {"$convert": {"input": "${}".format(field), "to": "long", "onError": 0, "onNull": 0}}}


def _row_filter_match(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    conditions: list[dict[str, Any]] = []
    for rule in rules:
        field = rule.get("field")
        if not isinstance(field, str) or not field:
            continue
        op = rule.get("op", "eq")
        value = rule.get("value")
        if op == "in":
            if isinstance(value, list) and value:
                conditions.append({field: {"$in": value}})
        elif op in {"ne", "gt", "gte", "lt", "lte"}:
            conditions.append({field: {"$" + op: value}})
        elif op == "eq":
            conditions.append({field: value})
    return conditions


def _coerce_year(year: str | int) -> list[Any]:
    """Match both string and numeric b_year."""
    values = [year]
    try:
        values.append(int(year))
    except (TypeError, ValueError):
        pass
    return values


def _formula_tree(report_key: str, kpi: dict[str, Any]):
    expr = kpi.get("expr")
    key = f"{report_key}::{expr}"
    tree = _formula_cache.get(key)
    if tree is None:
        try:
            tree = parse(expr)
        except FormulaError as exc:
            raise QueryError("KPI_FORMULA_INVALID", f"KPI '{kpi.get('id')}' สูตรไม่ถูกต้อง: {exc}")
        _formula_cache[key] = tree
    return tree


def _round(value: float | None, decimals: int) -> float | None:
    if value is None:
        return None
    return round(value, decimals)


def _kpi_values(report_key: str, kpi_defs: list[dict[str, Any]], num: int, den: int) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for kpi in kpi_defs:
        tree = _formula_tree(report_key, kpi)
        raw = evaluate(tree, num, den)
        decimals = int(kpi.get("decimals", 0))
        target = kpi.get("target")
        values[kpi["id"]] = {
            "id": kpi["id"],
            "label": kpi.get("label", kpi["id"]),
            "unit": kpi.get("unit", "count"),
            "direction": kpi.get("direction", "neutral"),
            "decimals": decimals,
            "target": target,
            "raw": raw,
            "value": _round(raw, decimals),
            "hasData": raw is not None,
            "smallSample": den < SMALL_SAMPLE_THRESHOLD,
            "gap": _round(target - raw, decimals) if target is not None and raw is not None else None,
        }
    return values


def _match(schema: dict[str, Any], year: str | int, unit_codes: list[str]) -> dict[str, Any]:
    unit_field = schemas.dimensions(schema)["unit"]
    return {
        "$and": [
            {"b_year": {"$in": _coerce_year(year)}},
            {unit_field: {"$in": unit_codes}},
            *_row_filter_match(schema.get("rowFilter") or []),
        ]
    }


def _default_year(table: str) -> str | None:
    years = schemas.years_coverage(table) or {}
    if not years:
        return None
    return max(years, key=lambda y: (int(y) if str(y).isdigit() else 0))


def _scope_units() -> list[str]:
    return sorted(units_index())


def run_query(
    report_key: str,
    year: str | int | None = None,
    units: list[str] | None = None,
    periods: list[str] | None = None,
    rollup: str = "pooled",
) -> dict[str, Any]:
    entry = schemas.get_entry(report_key)
    if entry is None:
        raise QueryError("SCHEMA_NOT_FOUND", f"ยังไม่มี schema สำหรับรายงาน '{report_key}'")
    schema = entry.schema
    table = schema.get("table")
    num_fields, den_fields, period_map = schemas.schema_fields(schema)
    kpi_defs = schema.get("kpis", [])

    if rollup not in POOL_MODES:
        raise QueryError("INVALID_ROLLUP", f"rollup ต้องเป็นหนึ่งใน {sorted(POOL_MODES)}")

    if year is None:
        year = _default_year(table)
    if year is None:
        raise QueryError("NO_DATA", "ยังไม่มีข้อมูลใน collection นี้")

    valid_periods = list(period_map)
    if periods:
        unknown = [p for p in periods if p not in period_map]
        if unknown:
            raise QueryError("INVALID_PERIOD", f"period ไม่รู้จัก: {', '.join(unknown)}")
        requested_periods = [p for p in periods if p in period_map]
    else:
        requested_periods = valid_periods

    scope = _scope_units()
    names = units_index()
    scope_set = set(scope)
    # None = ทุกหน่วย; [] = ไม่เลือกหน่วยใดเลย (pooled = 0)
    selected = scope if units is None else sorted({str(u) for u in units if str(u) in scope_set})

    # ---- aggregation-first: single pipeline ----
    match: dict[str, Any] = _match(schema, year, scope)
    accumulators: dict[str, Any] = {}
    for field in set(num_fields) | set(den_fields):
        accumulators["f_" + field] = _sum_expr(field)
    rows = {
        row["_id"]: row
        for row in db.get_db()[table].aggregate([{"$match": match}, {"$group": {"_id": "$hospcode", **accumulators}}])
    }

    # ---- Python pooling ----
    unit_totals: dict[str, dict[str, Any]] = {}
    for unit_code, row in rows.items():
        num = sum(row.get("f_" + f, 0) for f in num_fields)
        den = sum(row.get("f_" + f, 0) for f in den_fields)
        per_period = {
            pid: {
                "n": sum(row.get("f_" + f, 0) for f in pnum),
                "d": sum(row.get("f_" + f, 0) for f in pden),
            }
            for pid, (pnum, pden) in period_map.items()
        }
        unit_totals[unit_code] = {"num": num, "den": den, "periods": per_period}

    def pooled(unit_codes: list[str]) -> tuple[int, int]:
        num = den = 0
        for code in unit_codes:
            total = unit_totals.get(code)
            if total is not None:
                num += total["num"]
                den += total["den"]
        return num, den

    overall_num, overall_den = pooled(scope)
    overall_kpis = _kpi_values(report_key, kpi_defs, overall_num, overall_den)
    if rollup == "equal":
        overall_kpis = _equal_weight_kpis(report_key, kpi_defs, [unit_totals[c] for c in scope if c in unit_totals])

    selection_num, selection_den = pooled(selected)
    selection_kpis = _kpi_values(report_key, kpi_defs, selection_num, selection_den)

    def pooled_periods(unit_codes: list[str]) -> dict[str, dict[str, int]]:
        acc: dict[str, dict[str, int]] = {pid: {"n": 0, "d": 0} for pid in period_map}
        for code in unit_codes:
            total = unit_totals.get(code)
            if total is None:
                continue
            for pid, pd in total["periods"].items():
                acc[pid]["n"] += pd["n"]
                acc[pid]["d"] += pd["d"]
        return acc

    overall_periods = pooled_periods(scope)
    selection_periods = pooled_periods(selected)
    overall_period_kpis = {pid: _kpi_values(report_key, kpi_defs, p["n"], p["d"]) for pid, p in overall_periods.items()}
    selection_period_kpis = {pid: _kpi_values(report_key, kpi_defs, p["n"], p["d"]) for pid, p in selection_periods.items()}

    # ---- per-unit rows ----
    empty_kpi = {
        "id": "",
        "label": "",
        "unit": "count",
        "direction": "neutral",
        "decimals": 0,
        "target": None,
        "raw": None,
        "value": None,
        "hasData": False,
        "smallSample": False,
        "gap": None,
        "delta": None,
    }
    by_unit: list[dict[str, Any]] = []
    for unit_code in scope:
        total = unit_totals.get(unit_code)
        has_data = total is not None
        unit_num = total["num"] if total else 0
        unit_den = total["den"] if total else 0
        if has_data:
            kpis = _kpi_values(report_key, kpi_defs, unit_num, unit_den)
            for kid in kpis:
                kpis[kid]["delta"] = (
                    _round(kpis[kid]["raw"] - overall_kpis[kid]["raw"], kpis[kid]["decimals"])
                    if overall_kpis[kid]["raw"] is not None and kpis[kid]["raw"] is not None
                    else None
                )
        else:
            kpis = {
                k["id"]: {**empty_kpi, "id": k["id"], "label": k.get("label", k["id"]),
                          "decimals": int(k.get("decimals", 0)), "direction": k.get("direction", "neutral"),
                          "target": k.get("target"), "unit": k.get("unit", "count")}
                for k in kpi_defs
            }
        by_unit.append(
            {
                "hospcode": unit_code,
                "name": names.get(unit_code, unit_code),
                "numerator": unit_num,
                "denominator": unit_den,
                "hasData": has_data,
                "kpis": kpis,
                "periods": {
                    pid: (total["periods"].get(pid, {"n": 0, "d": 0}) if total else {"n": 0, "d": 0})
                    for pid in requested_periods
                },
            }
        )

    has_data_count = sum(1 for t in by_unit if t["hasData"])

    return {
        "reportKey": report_key,
        "reportName": (schemas.catalog_index().get(report_key) or {}).get("name", ""),
        "table": table,
        "schema": schema,
        "year": str(year),
        "rollup": rollup,
        "primaryKpi": schema.get("primaryKpi"),
        "periods": requested_periods,
        "scope": {"units": len(scope), "hasData": has_data_count, "noData": len(scope) - has_data_count},
        "kpis": [
            {"id": k.get("id"), "label": k.get("label"), "unit": k.get("unit", "count"),
             "decimals": int(k.get("decimals", 0)), "direction": k.get("direction", "neutral"),
             "target": k.get("target"), "expr": k.get("expr")}
            for k in kpi_defs
        ],
        "units": {"total": len(scope), "selected": selected, "names": names},
        "overall": {
            "numerator": overall_num,
            "denominator": overall_den,
            "kpis": overall_kpis,
            "periods": overall_periods,
            "periodKpis": overall_period_kpis,
        },
        "selection": {
            "numerator": selection_num,
            "denominator": selection_den,
            "kpis": selection_kpis,
            "periods": selection_periods,
            "periodKpis": selection_period_kpis,
        },
        "byUnit": by_unit,
    }


def _serialize(value: Any) -> Any:
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _serialize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_serialize(v) for v in value]
    return value


def run_raw(
    report_key: str,
    year: str | int | None = None,
    units: list[str] | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    entry = schemas.get_entry(report_key)
    if entry is None:
        raise QueryError("SCHEMA_NOT_FOUND", f"ยังไม่มี schema สำหรับรายงาน '{report_key}'")
    schema = entry.schema
    table = schema.get("table")

    page = max(1, int(page))
    page_size = min(max(1, int(page_size)), 1000)

    if year is None:
        year = _default_year(table)
    if year is None:
        raise QueryError("NO_DATA", "ยังไม่มีข้อมูลใน collection นี้")

    scope = _scope_units()
    selected = sorted({str(u) for u in units if str(u) in set(scope)}) if units else scope
    match = _match(schema, year, selected)

    collection = db.get_db()[table]
    total = collection.count_documents(match)
    cursor = collection.find(match, {"_id": 0}).sort("hospcode", 1).skip((page - 1) * page_size).limit(page_size)
    rows = [_serialize(doc) for doc in cursor]

    columns: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for key in row:
            if key not in seen:
                seen.add(key)
                columns.append(key)

    last_refreshed: str | None = None
    max_doc = collection.find(match, {"_refreshed_at": 1}).sort("_refreshed_at", -1).limit(1)
    for doc in max_doc:
        if doc.get("_refreshed_at"):
            last_refreshed = _serialize(doc["_refreshed_at"])

    return {
        "reportKey": report_key,
        "reportName": (schemas.catalog_index().get(report_key) or {}).get("name", ""),
        "table": table,
        "year": str(year),
        "filteredUnits": selected,
        "total": total,
        "page": page,
        "pageSize": page_size,
        "pages": max(1, -(-total // page_size)) if total else 0,
        "columns": columns,
        "rows": rows,
        "meta": {"lastRefreshed": last_refreshed},
    }


def _equal_weight_kpis(
    report_key: str, kpi_defs: list[dict[str, Any]], present: list[dict[str, Any]]
) -> dict[str, Any]:
    n = len(present)
    values: dict[str, Any] = {}
    for kpi in kpi_defs:
        tree = _formula_tree(report_key, kpi)
        decimals = int(kpi.get("decimals", 0))
        raw = None if n == 0 else sum((evaluate(tree, t["num"], t["den"]) or 0) for t in present) / n
        target = kpi.get("target")
        values[kpi["id"]] = {
            "id": kpi["id"],
            "label": kpi.get("label", kpi["id"]),
            "unit": kpi.get("unit", "count"),
            "direction": kpi.get("direction", "neutral"),
            "decimals": decimals,
            "target": target,
            "raw": raw,
            "value": _round(raw, decimals),
            "hasData": raw is not None and n > 0,
            "smallSample": False,
            "gap": _round(target - raw, decimals) if target is not None and raw is not None else None,
        }
    return values