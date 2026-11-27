# -*- coding: utf-8 -*-
"""Application settings loaded from environment + config/ JSON files."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent.parent


@dataclass(frozen=True)
class Settings:
    base_path: str
    mongo_uri: str
    config_dir: Path
    app_port: int = 8010
    auth_enabled: bool = False
    viewer_password: str = ""
    admin_password: str = ""
    secret_key: str = ""
    app_settings: dict = field(default_factory=dict)
    catalog: dict = field(default_factory=dict)
    units: dict = field(default_factory=dict)

    @property
    def app_name(self) -> str:
        return self.app_settings.get("appName", "CUP Dashboard")

    @property
    def years(self) -> list[str]:
        return self.app_settings.get("years", [])

    @property
    def default_year(self) -> str:
        return self.app_settings.get("defaultYear", "")


def normalize_base_path(value: str) -> str:
    value = (value or "").strip()
    if not value or value == "/":
        return ""
    if not value.startswith("/"):
        value = "/" + value
    return value.rstrip("/")


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env", override=False)
    config_dir = Path(os.environ.get("CONFIG_DIR", "config"))
    if not config_dir.is_absolute():
        config_dir = ROOT / config_dir

    def read_json(name: str) -> dict:
        path = config_dir / name
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def _env_bool(name: str, default: bool = False) -> bool:
        value = os.environ.get(name, "")
        if not value:
            return default
        return value.strip().lower() in {"1", "true", "yes", "on"}

    return Settings(
        base_path=normalize_base_path(os.environ.get("APP_BASE_PATH", "")),
        mongo_uri=os.environ.get("MONGO_URI", "").strip(),
        config_dir=config_dir,
        app_port=int(os.environ.get("APP_PORT", "8010") or 8010),
        auth_enabled=_env_bool("AUTH_ENABLED", False),
        viewer_password=os.environ.get("VIEWER_PASSWORD", "").strip(),
        admin_password=os.environ.get("ADMIN_PASSWORD", "").strip(),
        secret_key=(os.environ.get("SECRET_KEY", "") or os.environ.get("SESSION_SECRET", "")).strip(),
        app_settings=read_json("settings.json"),
        catalog=read_json("catalog.json"),
        units=read_json("units.json"),
    )


settings = load_settings()
