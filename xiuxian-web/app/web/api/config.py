# -*- coding: utf-8 -*-
"""Main configuration and schema endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ...services.config_schema import FIELD_DEFS, FIELD_NAMES, SECRET_FIELDS
from ...services.config_service import ConfigError, VersionConflict
from ..deps import get_db
from .common import require_admin, request_ip, success, verify_session_csrf

router = APIRouter(tags=["config"])


@router.get("/api/schema")
def schema(request: Request, db: Session = Depends(get_db),
           user=Depends(require_admin)):
    fields = []
    for definition in FIELD_DEFS:
        field = dict(definition)
        field["apply_mode"] = _apply_mode(field["name"])
        if field["type"] == "secret":
            field["secret_status"] = request.app.state.config.get_secret_status(
                db, field["name"])
        fields.append(field)
    return success({"fields": fields})


def _apply_mode(name: str) -> str:
    if name in {"ws_url", "access_token", "group_id", "self_qq"}:
        return "controlled-reconnect"
    if name in {"log_file", "log_backup_days"}:
        return "web-restart"
    if name == "bot_auto_start":
        return "next-web-start"
    if name == "bot_qq":
        return "hot-reload"
    return "hot-reload"


@router.get("/api/config/main")
def get_main_config(request: Request, db: Session = Depends(get_db),
                    user=Depends(require_admin)):
    values = request.app.state.config.load_values(db, include_secrets=False)
    for name in SECRET_FIELDS:
        values[name] = request.app.state.config.get_secret_status(db, name)
    return success({
        "version": request.app.state.config.get_version(db),
        "values": values,
    })


@router.put("/api/config/main")
async def put_main_config(request: Request, db: Session = Depends(get_db),
                          user=Depends(require_admin)):
    verify_session_csrf(request, user)
    try:
        payload = await request.json()
    except Exception as error:
        raise HTTPException(status_code=422, detail="请求体必须是 JSON") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("values"), dict):
        raise HTTPException(status_code=422, detail="请求需包含 version 和 values")
    if not isinstance(payload.get("version"), int):
        raise HTTPException(status_code=422, detail="version 必须是整数")

    values = payload["values"]
    unknown = sorted(set(values) - FIELD_NAMES)
    if unknown:
        raise HTTPException(status_code=422, detail={
            "message": "包含未知配置字段", "fields": unknown})
    submitted = dict(values)
    if "access_token" in submitted:
        if submitted["access_token"] is None:
            submitted["access_token"] = "__CLEAR__"
        elif not isinstance(submitted["access_token"], str):
            raise HTTPException(status_code=422, detail={
                "message": "访问令牌必须是字符串或 null",
                "fields": ["access_token"]})

    try:
        saved = request.app.state.config.save_main_config(
            db, submitted, payload["version"], user.username,
            request_ip(request))
    except VersionConflict as error:
        db.rollback()
        raise HTTPException(status_code=409, detail={
            "message": str(error), "current_version": error.current_version})
    except ConfigError as error:
        db.rollback()
        raise HTTPException(status_code=422, detail={
            "message": str(error)}) from error

    db.commit()
    try:
        application = request.app.state.control.reload_configuration(
            user.username, request_ip(request))
    except Exception as error:
        application = {"applied": False, "error": str(error)}
    return success({"version": saved["version"], "changed": saved["changed"],
                    "secrets_changed": saved["secrets_changed"],
                    "application": application}, "配置已保存")
