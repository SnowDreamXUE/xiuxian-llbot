# -*- coding: utf-8 -*-
"""Configuration loading and validation."""

import json
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.json"


def load_config() -> dict:
    if not CONFIG_PATH.is_file():
        raise SystemExit(
            f"未找到配置文件 {CONFIG_PATH}，请先复制 config.example.json 为 config.json 并填写"
        )

    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as config_file:
            cfg = json.load(config_file)
    except (OSError, json.JSONDecodeError) as error:
        raise SystemExit(f"读取 config.json 失败：{error}") from error

    if not isinstance(cfg, dict):
        raise SystemExit("config.json 顶层必须是 JSON 对象")

    ws_url = str(cfg.get("ws_url") or "").strip()
    if not ws_url.startswith(("ws://", "wss://")):
        raise SystemExit("config.json 的 ws_url 必须是 ws:// 或 wss:// 地址")
    cfg["ws_url"] = ws_url
    cfg["access_token"] = str(cfg.get("access_token") or "").strip()

    group_id = cfg.get("group_id")
    if isinstance(group_id, bool) or not str(group_id or "").strip().isdigit():
        raise SystemExit("config.json 的 group_id 必须是群号数字")
    cfg["group_id"] = int(group_id)

    try:
        reconnect_initial = float(cfg.get("reconnect_initial_seconds", 5))
        reconnect_max = float(cfg.get("reconnect_max_seconds", 60))
    except (TypeError, ValueError) as error:
        raise SystemExit("重连间隔必须是数字") from error
    if reconnect_initial < 1 or reconnect_max < reconnect_initial:
        raise SystemExit(
            "重连间隔必须满足 1 <= reconnect_initial_seconds <= reconnect_max_seconds"
        )
    cfg["reconnect_initial_seconds"] = reconnect_initial
    cfg["reconnect_max_seconds"] = reconnect_max

    cfg["output_dir"] = _resolve_output_path(cfg.get("output_dir"), "log")
    cfg["private_capture_enabled"] = bool(cfg.get("private_capture_enabled", True))
    cfg["captcha_capture_enabled"] = bool(cfg.get("captcha_capture_enabled", True))
    cfg["captcha_output_dir"] = _resolve_output_path(
        cfg.get("captcha_output_dir"), "log/captcha"
    )
    try:
        download_timeout = float(cfg.get("captcha_download_timeout", 20))
    except (TypeError, ValueError) as error:
        raise SystemExit("captcha_download_timeout 必须是数字") from error
    if download_timeout <= 0:
        raise SystemExit("captcha_download_timeout 必须大于 0")
    cfg["captcha_download_timeout"] = download_timeout

    try:
        backup_days = int(cfg.get("log_backup_days", 30))
    except (TypeError, ValueError) as error:
        raise SystemExit("log_backup_days 必须是数字") from error
    cfg["log_backup_days"] = max(backup_days, 1)
    return cfg


def _resolve_output_path(value, default: str) -> Path:
    path = Path(str(value or default))
    return path if path.is_absolute() else BASE_DIR / path
