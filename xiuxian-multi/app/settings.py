"""Deployment configuration for xiuxian-multi."""

import os
from dataclasses import dataclass


class SettingsError(RuntimeError):
    pass


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SettingsError(f"Missing required environment variable {name}")
    return value


def _integer(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError as error:
        raise SettingsError(f"{name} must be an integer") from error


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    db_pool_size: int
    db_connect_timeout: int
    app_secret_key: str
    web_host: str
    web_port: int
    environment: str
    bootstrap_admin_username: str
    bootstrap_admin_password: str
    session_cookie_name: str = "xiuxian_multi_session"
    csrf_cookie_name: str = "xiuxian_multi_csrf_preauth"


def load_settings() -> Settings:
    environment = os.environ.get("ENVIRONMENT", "development").strip().lower()
    if environment not in {"development", "production"}:
        raise SettingsError("ENVIRONMENT must be development or production")
    secret = _required("APP_SECRET_KEY")
    if len(secret) < 32:
        raise SettingsError("APP_SECRET_KEY must contain at least 32 characters")
    return Settings(
        db_host=_required("DB_HOST"),
        db_port=_integer("DB_PORT", 3306),
        db_name=os.environ.get("DB_NAME", "").strip() or "xiuxian_multi",
        db_user=_required("DB_USER"),
        db_password=_required("DB_PASSWORD"),
        db_pool_size=max(_integer("DB_POOL_SIZE", 10), 1),
        db_connect_timeout=max(_integer("DB_CONNECT_TIMEOUT", 10), 1),
        app_secret_key=secret,
        web_host=os.environ.get("WEB_HOST", "127.0.0.1").strip() or "127.0.0.1",
        web_port=_integer("WEB_PORT", 8810),
        environment=environment,
        bootstrap_admin_username=os.environ.get("BOOTSTRAP_ADMIN_USERNAME", "").strip(),
        bootstrap_admin_password=os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", ""),
    )
