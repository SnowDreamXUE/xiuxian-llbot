# -*- coding: utf-8 -*-
"""Versioned list and captcha settings endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.orm import BotSetting
from ...services.config_service import ConfigError, SINGLETON_ID
from ..deps import get_db
from .common import read_json_object, request_ip, require_admin, success, verify_session_csrf

router = APIRouter(prefix="/api/config", tags=["config"])

LIST_KEYS = {
    "dual-partners", "gift-whitelist", "custom-commands", "captcha-providers",
}


@router.get("/lists/{key}")
def get_list(key: str, request: Request, db: Session = Depends(get_db),
             user=Depends(require_admin)):
    config = request.app.state.config
    if key == "dual-partners":
        items = config.list_dual_partners(db)
    elif key == "gift-whitelist":
        items = config.list_gift_whitelist(db)
    elif key == "custom-commands":
        items = config.list_custom_commands(db)
    elif key == "captcha-providers":
        items = config.list_captcha_providers(db)
    else:
        raise HTTPException(status_code=404, detail="名单类型不存在")
    return success({"version": config.get_version(db), "items": items})


@router.put("/lists/{key}")
async def put_list(key: str, request: Request, db: Session = Depends(get_db),
                   user=Depends(require_admin)):
    verify_session_csrf(request, user)
    payload = await read_json_object(request)
    if not isinstance(payload.get("version"), int):
        raise HTTPException(status_code=422, detail="version 必须是整数")
    if not isinstance(payload.get("items"), list):
        raise HTTPException(status_code=422, detail="items 必须是数组")
    if key not in LIST_KEYS:
        raise HTTPException(status_code=404, detail="名单类型不存在")

    setting = db.scalar(select(BotSetting).where(
        BotSetting.id == SINGLETON_ID).with_for_update())
    if setting is None:
        request.app.state.config.ensure_singleton(db)
        setting = db.scalar(select(BotSetting).where(
            BotSetting.id == SINGLETON_ID).with_for_update())
    if setting.version != payload["version"]:
        db.rollback()
        raise HTTPException(status_code=409, detail={
            "message": "配置已被他人修改，请刷新后重试",
            "current_version": setting.version,
        })

    try:
        items = payload["items"]
        config = request.app.state.config
        if key == "dual-partners":
            config.save_dual_partners(db, items, user.username)
        elif key == "gift-whitelist":
            config.save_gift_whitelist(db, items, user.username)
        elif key == "custom-commands":
            config.save_custom_commands(db, items, user.username)
        else:
            config.save_captcha_providers(db, items, user.username)
        db.commit()
    except ConfigError as error:
        db.rollback()
        raise HTTPException(status_code=422, detail={"message": str(error)}) from error

    application = request.app.state.control.reload_configuration(
        user.username, request_ip(request))
    return success({"version": setting.version, "application": application}, "名单已保存")


@router.get("/captcha/settings")
def get_captcha_settings(request: Request, db: Session = Depends(get_db),
                         user=Depends(require_admin)):
    setting = request.app.state.config.get_captcha_settings(db)
    values = request.app.state.config.load_values(db, include_secrets=False)
    enabled = bool(values.get("captcha_ai_enabled", True) and setting.enabled)
    return success({
        "version": request.app.state.config.get_version(db),
        "values": {
            "enabled": enabled,
            "timeout": setting.timeout,
            "confidence_threshold": float(setting.confidence_threshold),
            "click_action": setting.click_action or values.get(
                "captcha_click_action", "click_inline_keyboard_button"),
        },
    })


@router.put("/captcha/settings")
async def put_captcha_settings(request: Request, db: Session = Depends(get_db),
                              user=Depends(require_admin)):
    verify_session_csrf(request, user)
    payload = await read_json_object(request)
    if not isinstance(payload.get("version"), int) or not isinstance(
            payload.get("values"), dict):
        raise HTTPException(status_code=422, detail="请求需包含 version 和 values")
    setting_row = db.scalar(select(BotSetting).where(
        BotSetting.id == SINGLETON_ID).with_for_update())
    if setting_row is None:
        request.app.state.config.ensure_singleton(db)
        setting_row = db.scalar(select(BotSetting).where(
            BotSetting.id == SINGLETON_ID).with_for_update())
    if setting_row.version != payload["version"]:
        db.rollback()
        raise HTTPException(status_code=409, detail={
            "message": "配置已被他人修改，请刷新后重试",
            "current_version": setting_row.version,
        })

    values = payload["values"]
    allowed = {"enabled", "timeout", "confidence_threshold", "click_action"}
    unknown = sorted(set(values) - allowed)
    if unknown:
        raise HTTPException(status_code=422, detail={
            "message": "包含未知验证码字段", "fields": unknown})
    if "enabled" in values and not isinstance(values["enabled"], bool):
        raise HTTPException(status_code=422, detail={
            "message": "enabled 必须是布尔值", "fields": ["enabled"]})
    if "timeout" in values and (not isinstance(values["timeout"], int)
                                or isinstance(values["timeout"], bool)
                                or not 5 <= values["timeout"] <= 600):
        raise HTTPException(status_code=422, detail={
            "message": "timeout 必须是 5 到 600 之间的整数",
            "fields": ["timeout"]})
    if "click_action" in values and not isinstance(values["click_action"], str):
        raise HTTPException(status_code=422, detail={
            "message": "click_action 必须是字符串",
            "fields": ["click_action"]})
    try:
        config = request.app.state.config
        captcha = config.get_captcha_settings(db)
        merged = {
            "enabled": values.get("enabled", captcha.enabled),
            "timeout": values.get("timeout", captcha.timeout),
            "confidence_threshold": values.get(
                "confidence_threshold", float(captcha.confidence_threshold)),
            "click_action": values.get(
                "click_action", captcha.click_action or "click_inline_keyboard_button"),
        }
        config.save_captcha_settings(
            db, merged, user.username, bump_version=False)
        main_values = {}
        if "enabled" in values:
            main_values["captcha_ai_enabled"] = values["enabled"]
        if "click_action" in values:
            main_values["captcha_click_action"] = values["click_action"]
        if main_values:
            config.save_main_config(
                db, main_values, payload["version"], user.username,
                request_ip(request))
        else:
            setting_row.version += 1
            setting_row.updated_by = user.username
        db.commit()
    except (ConfigError, ValueError) as error:
        db.rollback()
        raise HTTPException(status_code=422, detail={"message": str(error)}) from error

    application = request.app.state.control.reload_configuration(
        user.username, request_ip(request))
    return success({"version": setting_row.version,
                    "application": application}, "验证码设置已保存")
