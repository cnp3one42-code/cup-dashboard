# -*- coding: utf-8 -*-
"""Read-only MongoDB access."""
from __future__ import annotations

from pymongo import MongoClient
from pymongo.database import Database
from pymongo.uri_parser import parse_uri

from .config import settings

_client: MongoClient | None = None


def get_client() -> MongoClient:
    global _client
    if _client is None:
        if not settings.mongo_uri:
            raise RuntimeError("MONGO_URI is not set")
        _client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=5000, appname="cup-dashboard")
    return _client


def get_db() -> Database:
    parts = parse_uri(settings.mongo_uri)
    name = parts.get("database") or "data_cup_li"
    return get_client()[name]


def ping() -> bool:
    try:
        get_client().admin.command("ping")
        return True
    except Exception:  # noqa: BLE001
        return False
