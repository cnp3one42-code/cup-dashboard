# -*- coding: utf-8 -*-
"""FastAPI entry point for the CUP dashboard (M0 skeleton)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import auth, db, query, schemas
from .config import ROOT, settings

APP_VERSION = "0.4.0"

api = APIRouter(prefix=f"{settings.base_path}/api")

app = FastAPI(title=settings.app_name, version=APP_VERSION, docs_url=f"{settings.base_path}/api/docs", openapi_url=f"{settings.base_path}/api/openapi.json")


@api.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "app": "cup-dashboard",
        "version": APP_VERSION,
        "basePath": settings.base_path or "/",
        "db": "ok" if db.ping() else "down",
        "authEnabled": settings.auth_enabled,
    }


class LoginRequest(BaseModel):
    username: str
    password: str


@api.post("/auth/login")
def login(body: LoginRequest) -> JSONResponse:
    user = auth.authenticate(body.username, body.password)
    if user is None:
        return JSONResponse({"error": {"code": "AUTH_FAILED", "message": "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง"}}, status_code=401)
    response = JSONResponse({"user": {"username": user["username"], "role": user["role"]}, "authEnabled": settings.auth_enabled})
    auth.attach_session(response, user)
    return response


@api.get("/auth/me")
def me(request: Request) -> dict:
    user = auth.current_user(request)
    return {
        "authEnabled": settings.auth_enabled,
        "user": {"username": user["username"], "role": user["role"]} if user else None,
    }


@api.post("/auth/logout")
def logout() -> JSONResponse:
    response = JSONResponse({"ok": True})
    auth.detach_session(response)
    return response


def _coverage() -> dict:
    survey_path = ROOT / "tmp" / "survey.json"
    tables_in_db = None
    if survey_path.exists():
        try:
            survey = json.loads(survey_path.read_text(encoding="utf-8"))
            tables_in_db = survey.get("coverage", {}).get("tablesInDb")
        except (OSError, json.JSONDecodeError):
            tables_in_db = None
    counts = settings.catalog.get("counts", {})
    return {
        "configuredReports": len(schemas.all_entries()),
        "totalReports": counts.get("reports"),
        "tablesInCatalog": counts.get("uniqueTables"),
        "tablesInDb": tables_in_db,
    }


@api.get("/meta", dependencies=[Depends(auth.require_auth)])
def meta() -> dict:
    return {
        "app": "cup-dashboard",
        "appName": settings.app_name,
        "version": APP_VERSION,
        "basePath": settings.base_path or "/",
        "bYears": settings.years,
        "defaultYear": settings.default_year,
        "units": settings.units.get("units", []),
        "coverage": _coverage(),
        "catalogCounts": settings.catalog.get("counts", {}),
        "catalogGeneratedAt": settings.catalog.get("generatedAt"),
    }


@api.get("/catalog", dependencies=[Depends(auth.require_auth)])
def catalog() -> JSONResponse:
    if not settings.catalog:
        return JSONResponse({"error": {"code": "CATALOG_MISSING", "message": "config/catalog.json not found"}}, status_code=500)
    return JSONResponse(settings.catalog)


@api.get("/reports/{key}", dependencies=[Depends(auth.require_auth)])
def report_detail(key: str):
    result = schemas.describe(key)
    if result is None:
        return JSONResponse(
            {"error": {"code": "SCHEMA_NOT_FOUND", "message": f"ยังไม่มี schema สำหรับรายงาน '{key}'"}},
            status_code=404,
        )
    return result


class QueryRequest(BaseModel):
    key: str
    year: str | int | None = None
    units: list[str] | None = None
    periods: list[str] | None = None
    rollup: str = "pooled"


@api.post("/query", dependencies=[Depends(auth.require_auth)])
def run_query(body: QueryRequest) -> JSONResponse:
    try:
        return JSONResponse(query.run_query(body.key, body.year, body.units, body.periods, body.rollup))
    except query.QueryError as exc:
        return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=400)


@api.get("/raw/{key}", dependencies=[Depends(auth.require_auth)])
def raw_detail(key: str, year: str | int | None = None, units: str | None = None, page: int = 1, page_size: int = 50) -> JSONResponse:
    unit_list = [u for u in units.split(",") if u] if units is not None else None
    try:
        return JSONResponse(query.run_raw(key, year, unit_list, page, page_size))
    except query.QueryError as exc:
        return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=400)


@api.get("/overview", dependencies=[Depends(auth.require_auth)])
def overview(year: str | int | None = None, units: str | None = None) -> dict:
    """ผลงานรวมของทุกหมวดหมู่ตามหน่วยที่เลือก: ใช้ selection (pooled เฉพาะหน่วยที่เลือก)
    ของ KPI หลักของแต่ละรายงาน, เฉลี่ยรวมทุกหมวด + แยกตามหมวดใหญ่."""
    if year is None:
        year = settings.default_year or None
    unit_list = [u for u in units.split(",") if u] if units is not None else None
    catalog = schemas.catalog_index()
    reports: list[dict] = []
    resolved_year: str | None = None
    for key, entry in sorted(schemas.all_entries().items()):
        try:
            result = query.run_query(key, year=year, units=unit_list)
        except query.QueryError:
            continue
        if resolved_year is None:
            resolved_year = result["year"]
        primary = result["primaryKpi"]
        kpi = result["selection"]["kpis"].get(primary)
        if kpi is None or kpi["value"] is None:
            continue
        reports.append(
            {
                "reportKey": key,
                "name": result["reportName"] or (entry.schema.get("menu") or {}).get("name", "") or key,
                "category": (catalog.get(key) or {}).get("main", ""),
                "sub": (catalog.get(key) or {}).get("sub", ""),
                "primaryKpi": primary,
                "label": kpi["label"],
                "unit": kpi["unit"],
                "value": kpi["value"],
                "raw": kpi["raw"],
                "target": kpi["target"],
            }
        )

    def mean(items: list[dict]) -> float | None:
        vals = [r["value"] for r in items if isinstance(r["value"], (int, float))]
        return round(sum(vals) / len(vals), 1) if vals else None

    by_category: dict[str, list[dict]] = {}
    for r in reports:
        by_category.setdefault(r["category"], []).append(r)
    # แสดงทุกหมวดใหญ่จาก catalog (แม้ยังไม่มี schema/ข้อมูล -> overall=null)
    category_names = [str(main.get("main") or "") for main in settings.catalog.get("menu", [])]
    for name in by_category:
        if name not in category_names:
            category_names.append(name)
    categories = [
        {"name": name, "reportCount": len(by_category.get(name, [])), "overall": mean(by_category.get(name, []))}
        for name in category_names
    ]
    return {
        "year": resolved_year,
        "count": len(reports),
        "overall": mean(reports),
        "categories": categories,
        "reports": reports,
    }


@api.get("/schemas", dependencies=[Depends(auth.require_auth)])
def schemas_list() -> dict:
    out = []
    for key, entry in sorted(schemas.all_entries().items()):
        table = entry.schema.get("table", "")
        exists, _ = schemas.collection_fields(table)
        out.append(
            {
                "reportKey": key,
                "table": table,
                "ok": (schemas.validate(key) or {}).get("ok", False),
                "tableExists": exists,
            }
        )
    return {"reports": out}


@api.get("/admin/schemas", dependencies=[Depends(auth.require_admin)])
def admin_schemas() -> dict:
    return schemas.summary()


@api.post("/admin/schemas/reload", dependencies=[Depends(auth.require_admin)])
def admin_schemas_reload() -> dict:
    return schemas.reload()


app.include_router(api)

# Serve the built frontend when it exists (M1+); API routes are registered first.
# SPAStaticFiles returns index.html for unknown paths so client-side routes
# (deep links) don't 404 on refresh.
class SPAStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404:
                return await super().get_response("index.html", scope)
            raise


dist_dir = Path(ROOT) / "frontend" / "dist"
if dist_dir.exists():
    app.mount(settings.base_path or "/", SPAStaticFiles(directory=dist_dir, html=True), name="web")
else:
    @app.get(settings.base_path or "/")
    def root() -> dict:
        return {"app": "cup-dashboard", "message": "frontend build not found yet", "api": f"{settings.base_path}/api/health"}


def main() -> None:
    import uvicorn

    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=settings.app_port, reload=os.environ.get("RELOAD", "0") == "1")


if __name__ == "__main__":
    main()
