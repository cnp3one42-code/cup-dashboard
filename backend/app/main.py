# -*- coding: utf-8 -*-
"""FastAPI entry point for the CUP dashboard (M0 skeleton)."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .config import ROOT, settings

APP_VERSION = "0.3.1"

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
    }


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
        "configuredReports": 0,
        "totalReports": counts.get("reports"),
        "tablesInCatalog": counts.get("uniqueTables"),
        "tablesInDb": tables_in_db,
    }


@api.get("/meta")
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


@api.get("/catalog")
def catalog() -> JSONResponse:
    if not settings.catalog:
        return JSONResponse({"error": {"code": "CATALOG_MISSING", "message": "config/catalog.json not found"}}, status_code=500)
    return JSONResponse(settings.catalog)


app.include_router(api)

# Serve the built frontend when it exists (M1+); API routes are registered first.
dist_dir = Path(ROOT) / "frontend" / "dist"
if dist_dir.exists():
    app.mount(settings.base_path or "/", StaticFiles(directory=dist_dir, html=True), name="web")
else:
    @app.get(settings.base_path or "/")
    def root() -> dict:
        return {"app": "cup-dashboard", "message": "frontend build not found yet", "api": f"{settings.base_path}/api/health"}
