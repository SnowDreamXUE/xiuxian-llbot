"""Versioned API for authentication, account scope, operations, and logs."""

from __future__ import annotations

import ipaddress
import json
import logging
import secrets
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from ..auth.passwords import hash_password, verify_password
from ..auth.service import AuthService
from ..bot.features.base import FeatureResult
from ..log_setup import BACKUP_COUNT, DEFAULT_LOG_ROOT, MAX_BYTES
from ..models.orm import (
    AccountCaptchaSetting, AccountListItem, AppUser, AuditLog, BotAccount,
    BotAccountSetting, BotLog, CaptchaProvider, RuntimeEvent, SystemLog,
    SystemSetting, SystemSettingValue, WebSession,
)
from ..services.config_schema import FIELD_DEFS, ConfigError
from ..services.config_service import VersionConflict
from .deps import _get_user, account_access, current_user, csrf_protected, require_admin


router = APIRouter(prefix="/api")
SESSION_COOKIE = "xiuxian_multi_session"
CSRF_COOKIE = "xiuxian_multi_csrf_preauth"
SAFE_SYSTEM_FIELDS = {
    "bot_log_path", "system_log_path", "log_max_bytes", "log_backup_count",
    "log_retention_days", "log_max_total_bytes", "provider_endpoint_allowlist",
}
NUMERIC_SYSTEM_FIELDS = {
    "log_max_bytes", "log_backup_count", "log_retention_days",
    "log_max_total_bytes",
}


def envelope(data=None, message: str = "ok") -> dict:
    return {"code": 0, "message": message, "data": data}


def _required_bool(value, field: str) -> bool:
    if not isinstance(value, bool):
        raise HTTPException(status_code=422, detail=f"{field} 必须是布尔值")
    return value


def _db(request: Request, callback):
    with request.app.state.session_factory.begin() as db:
        return callback(db)


async def db_call(request: Request, callback):
    return await run_in_threadpool(_db, request, callback)


def _audit(db, actor_id: int, event: str, account_id=None, detail=None):
    db.add(AuditLog(actor_user_id=actor_id, account_id=account_id,
                    event=event, detail=json.dumps(
                        detail or {}, ensure_ascii=False)[:4000]))


def _user_row(user: AppUser) -> dict:
    return {"id": user.id, "username": user.username, "role": user.role,
            "is_active": user.is_active,
            "must_change_password": user.must_change_password,
            "created_at": user.created_at.isoformat() if user.created_at else None}


def _session_data(db, user: AppUser) -> tuple[str, str, dict]:
    now = datetime.utcnow()
    token = secrets.token_urlsafe(48)
    csrf = secrets.token_urlsafe(32)
    db.add(WebSession(
        token_hash=__import__("hashlib").sha256(token.encode()).hexdigest(),
        user_id=user.id, csrf_token=csrf, created_at=now, last_seen_at=now,
        idle_expires_at=now + timedelta(hours=8),
        absolute_expires_at=now + timedelta(hours=24)))
    db.flush()
    return token, csrf, _user_row(user)


def _set_session_cookies(response: Response, request: Request,
                         token: str, csrf: str) -> None:
    secure = request.app.state.settings.environment == "production"
    response.set_cookie(SESSION_COOKIE, token, httponly=True, secure=secure,
                        samesite="lax", max_age=86400, path="/")
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, secure=secure,
                        samesite="lax", max_age=86400, path="/")


@router.get("/auth/csrf")
def issue_csrf(request: Request, response: Response):
    max_age = 86400
    try:
        token = _get_user(request, request.cookies.get(SESSION_COOKIE))["csrf_token"]
    except HTTPException as error:
        if error.status_code != 401:
            raise
        token = request.cookies.get(CSRF_COOKIE) or secrets.token_urlsafe(32)
        max_age = 1800
    secure = request.app.state.settings.environment == "production"
    response.set_cookie(CSRF_COOKIE, token, httponly=False, secure=secure,
                        samesite="lax", max_age=max_age, path="/")
    return envelope({"token": token})


@router.post("/auth/login")
async def login(request: Request, response: Response, body: dict):
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get("X-CSRF-Token")
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise HTTPException(status_code=403, detail="CSRF 校验失败")
    peer = request.client.host if request.client else "unknown"
    limiter = request.app.state.login_failures
    now = datetime.utcnow()
    recent = [stamp for stamp in limiter.get(peer, [])
              if now - stamp < timedelta(minutes=5)]
    if len(recent) >= 10:
        raise HTTPException(status_code=429, detail="登录失败次数过多，请稍后重试")

    def authenticate(db):
        username = str(body.get("username") or "").strip()
        user = db.scalar(select(AppUser).where(AppUser.username == username))
        if user is None or not user.is_active or not verify_password(
                str(body.get("password") or ""), user.password_hash):
            return None
        token, csrf, public_user = _session_data(db, user)
        return token, csrf, public_user

    result = await db_call(request, authenticate)
    if result is None:
        recent.append(now)
        limiter[peer] = recent
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    limiter.pop(peer, None)
    token, csrf, public_user = result
    _set_session_cookies(response, request, token, csrf)
    return envelope({"user": public_user})


@router.get("/auth/me")
async def me(user=Depends(current_user)):
    return envelope({key: value for key, value in user.items()
                     if key not in {"csrf_token", "session_id"}})


@router.post("/auth/logout")
async def logout(request: Request, response: Response,
                 user=Depends(csrf_protected)):
    session_id = user["session_id"]
    await db_call(request, lambda db: setattr(
        db.get(WebSession, session_id), "revoked_at", datetime.utcnow()))
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return envelope({})


@router.post("/auth/password")
async def change_password(request: Request, response: Response, body: dict,
                          user=Depends(csrf_protected)):
    password = str(body.get("password") or "")
    try:
        new_hash = hash_password(password)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    current_session_id = user["session_id"]

    def update(db):
        row = db.get(AppUser, user["id"])
        row.password_hash = new_hash
        row.must_change_password = False
        db.execute(select(WebSession).where(
            WebSession.user_id == user["id"],
            WebSession.revoked_at.is_(None)).with_for_update())
        for session in db.scalars(select(WebSession).where(
                WebSession.user_id == user["id"],
                WebSession.revoked_at.is_(None))):
            if session.id != current_session_id:
                session.revoked_at = datetime.utcnow()
        _audit(db, user["id"], "user.change_password")
        return True

    await db_call(request, update)
    return envelope({"changed": True})


@router.post("/admin/users")
async def create_user(request: Request, body: dict,
                      admin=Depends(require_admin)):
    role = str(body.get("role") or "")
    username = str(body.get("username") or "")
    password = str(body.get("password") or "")
    auth = AuthService(request.app.state.config)

    def create(db):
        if role == "admin":
            user = auth.create_admin(db, username, password,
                                     actor=db.get(AppUser, admin["id"]))
            return {"user": _user_row(user), "account": None}
        if role == "owner":
            initial = body.get("initial_config", {})
            if not isinstance(initial, dict):
                raise ConfigError("初始连接设置必须是对象")
            owner, account = auth.create_owner_with_account(
                db, username=username, password=password,
                login_qq=body.get("login_qq"), bot_name=str(body.get("bot_name") or ""),
                initial_config=initial, actor=db.get(AppUser, admin["id"]))
            _audit(db, admin["id"], "account.create", account.id,
                   {"owner_id": owner.id})
            return {"user": _user_row(owner), "account": _account_row(account)}
        raise ConfigError("角色只能是 admin 或 owner")

    try:
        return envelope(await db_call(request, create), "用户已创建")
    except IntegrityError as error:
        raise HTTPException(status_code=422, detail="用户名已存在") from error
    except (ValueError, ConfigError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def _account_row(account: BotAccount) -> dict:
    return {"id": account.id, "name": account.name,
            "owner_user_id": account.owner_user_id,
            "login_qq": account.login_qq, "enabled": account.enabled,
            "auto_start": account.auto_start,
            "deleted_at": account.deleted_at.isoformat()
            if account.deleted_at else None}


@router.get("/admin/users")
async def list_users(request: Request, _admin=Depends(require_admin)):
    def query(db):
        users = db.scalars(select(AppUser).order_by(AppUser.id)).all()
        accounts = {account.owner_user_id: account for account in db.scalars(
            select(BotAccount).where(BotAccount.deleted_at.is_(None)))}
        result = []
        for user in users:
            row = _user_row(user)
            row["account"] = (_account_row(accounts[user.id])
                              if user.id in accounts else None)
            result.append(row)
        return result
    return envelope(await db_call(request, query))


@router.get("/accounts")
async def list_accounts(request: Request, user=Depends(current_user)):
    def query(db):
        statement = select(BotAccount).where(BotAccount.deleted_at.is_(None))
        if user["role"] != "admin":
            statement = statement.where(BotAccount.owner_user_id == user["id"])
        return [_account_row(row) for row in db.scalars(statement.order_by(BotAccount.id))]
    return envelope(await db_call(request, query))


@router.get("/accounts/{account_id}")
async def account_summary(request: Request, account_id: int,
                          _user=Depends(account_access)):
    return envelope(await db_call(request, lambda db:
        _account_row(db.get(BotAccount, account_id))))


@router.patch("/accounts/{account_id}")
async def patch_account(request: Request, account_id: int, body: dict,
                        user=Depends(account_access)):
    return await _update_account(request, account_id, body, user)


@router.get("/accounts/{account_id}/config")
async def get_account_config(request: Request, account_id: int,
                             _user=Depends(account_access)):
    config = await db_call(request, lambda db:
        request.app.state.config.get_account_config(db, account_id))
    return envelope(config)


@router.get("/accounts/{account_id}/config/schema")
async def get_account_config_schema(request: Request, account_id: int,
                                    _user=Depends(account_access)):
    config = await db_call(request, lambda db:
        request.app.state.config.get_account_config(db, account_id))
    fields = [dict(field) | {
        "apply_mode": ("controlled-reconnect" if field["name"] in
                       {"ws_url", "access_token", "group_id", "bot_qq"} else "hot-reload"),
        "secret_status": config["secret_status"].get(field["name"]),
    } for field in FIELD_DEFS]
    fields.insert(0, {
        "name": "self_qq", "label": "挂机 QQ", "type": "qq",
        "default": config["self_qq"], "read_only": True,
        "desc": "建档时绑定，创建后不可更改。",
    })
    return envelope({"fields": fields})


@router.put("/accounts/{account_id}/config")
async def save_account_config(request: Request, account_id: int, body: dict,
                              user=Depends(account_access)):
    values = body.get("values")
    if not isinstance(values, dict):
        raise HTTPException(status_code=422, detail="values 必须是对象")
    if "auto_start" in values and user["role"] != "admin":
        raise HTTPException(status_code=403, detail="只有管理员可修改自动启动")
    try:
        def save(db):
            config = request.app.state.config
            config.save_account_config(
                db, account_id, values, int(body.get("version", 0)), user["id"])
            return config.get_account_config(db, account_id)
        result = await db_call(request, save)
        result["application"] = await _reload_account(request, account_id, user)
        return envelope(result, "配置已保存")
    except VersionConflict as error:
        raise HTTPException(status_code=409, detail={
            "message": str(error), "current_version": error.current_version}) from error
    except (ValueError, ConfigError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/accounts/{account_id}/lists/{list_name}")
async def get_account_list(request: Request, account_id: int,
                           list_name: str, _user=Depends(account_access)):
    items = await db_call(request, lambda db:
        request.app.state.config.list_items(db, account_id, list_name))
    return envelope(items)


@router.put("/accounts/{account_id}/lists/{list_name}")
async def replace_account_list(request: Request, account_id: int,
                               list_name: str, body: dict,
                               user=Depends(account_access)):
    try:
        version = await db_call(request, lambda db:
            request.app.state.config.replace_list(
                db, account_id, list_name, body.get("items") or [], user["id"],
                int(body.get("version", 0))))
        await _reload_account(request, account_id, user)
        return envelope({"version": version})
    except VersionConflict as error:
        raise HTTPException(status_code=409, detail={
            "message": str(error), "current_version": error.current_version}) from error
    except (ValueError, ConfigError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/accounts/{account_id}/captcha")
async def get_captcha_settings(request: Request, account_id: int,
                               user=Depends(account_access)):
    def query(db):
        row = db.get(AccountCaptchaSetting, account_id)
        available = request.app.state.config.provider_availability(db, account_id)
        return {"enabled": row.enabled, "provider_mode": row.provider_mode,
                "timeout_seconds": row.timeout_seconds,
                "confidence_threshold": float(row.confidence_threshold),
                "click_action": row.click_action,
                "version": db.get(BotAccountSetting, account_id).version,
                **available}
    return envelope(await db_call(request, query))


@router.put("/accounts/{account_id}/captcha")
async def save_captcha_settings(request: Request, account_id: int,
                                body: dict, user=Depends(account_access)):
    try:
        version = await db_call(request, lambda db:
            request.app.state.config.save_captcha_settings(
                db, account_id, body, int(body.get("version", 0)),
                db.get(AppUser, user["id"])))
        await _reload_account(request, account_id, user)
        return envelope({"version": version})
    except VersionConflict as error:
        raise HTTPException(status_code=409, detail={
            "message": str(error), "current_version": error.current_version}) from error
    except (ValueError, ConfigError, PermissionError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/captcha/providers")
async def get_system_providers(request: Request, admin=Depends(require_admin)):
    rows = await db_call(request, lambda db:
        request.app.state.config.provider_status(
            db, db.get(AppUser, admin["id"])))
    return envelope(rows)


@router.put("/captcha/providers")
async def replace_system_providers(request: Request, body: dict,
                                   admin=Depends(require_admin)):
    providers = body.get("providers") or []
    _validate_provider_endpoints(request, providers)
    try:
        version = await db_call(request, lambda db:
            request.app.state.config.replace_providers(
                db, providers, db.get(AppUser, admin["id"]),
                expected_version=int(body["version"]) if "version" in body else None))
        results = await request.app.state.control.reload_provider_scope("system")
        rows = await db_call(request, lambda db:
            request.app.state.config.provider_status(
                db, db.get(AppUser, admin["id"])))
        return envelope({"providers": rows, "reload": results, "version": version})
    except VersionConflict as error:
        raise HTTPException(status_code=409, detail={
            "message": str(error), "current_version": error.current_version}) from error
    except (ValueError, ConfigError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.delete("/captcha/providers")
async def clear_system_providers(request: Request, admin=Depends(require_admin)):
    version = await db_call(request, lambda db:
        request.app.state.config.replace_providers(
            db, [], db.get(AppUser, admin["id"])))
    results = await request.app.state.control.reload_provider_scope("system")
    return envelope({"providers": [], "reload": results, "version": version})


@router.get("/accounts/{account_id}/providers")
async def get_account_providers(request: Request, account_id: int,
                                user=Depends(account_access)):
    rows = await db_call(request, lambda db:
        request.app.state.config.provider_status(
            db, db.get(AppUser, user["id"]), account_id))
    return envelope(rows)


@router.put("/accounts/{account_id}/providers")
async def replace_account_providers(request: Request, account_id: int,
                                    body: dict, user=Depends(account_access)):
    providers = body.get("providers") or []
    _validate_provider_endpoints(request, providers)
    try:
        def replace(db):
            config = request.app.state.config
            actor = db.get(AppUser, user["id"])
            version = config.replace_providers(
                db, providers, actor, account_id,
                expected_version=int(body["version"]) if "version" in body else None)
            return {"version": version, "providers": config.provider_status(db, actor, account_id),
                    **config.provider_availability(db, account_id)}
        payload = await db_call(request, replace)
        result = await request.app.state.control.reload_provider_scope(
            "account", account_id)
        return envelope({**payload, "reload": result})
    except VersionConflict as error:
        raise HTTPException(status_code=409, detail={
            "message": str(error), "current_version": error.current_version}) from error
    except (ValueError, ConfigError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def _validate_provider_endpoints(request: Request, providers: list[dict]) -> None:
    if not isinstance(providers, list) or any(
            not isinstance(provider, dict) for provider in providers):
        raise HTTPException(status_code=422, detail="providers 必须是对象列表")
    allowlist = request.app.state.system_config.get("provider_endpoint_allowlist", [])
    allowed = {str(host).lower() for host in allowlist}
    for provider in providers:
        parsed = urlparse(str(provider.get("base_url") or ""))
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not host or parsed.username or parsed.password:
            raise HTTPException(status_code=422, detail="Provider endpoint 必须是安全 HTTPS 地址")
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address and (not address.is_global):
            raise HTTPException(status_code=422, detail="Provider endpoint 不能指向本地或私有网络")
        if host in {"localhost", "metadata.google.internal"} or host.endswith(".local"):
            raise HTTPException(status_code=422, detail="Provider endpoint 不能指向本地网络")
        if host not in allowed:
            raise HTTPException(status_code=422, detail="Provider endpoint 不在管理员 allowlist 中")


async def _reload_account(request: Request, account_id: int, user: dict):
    control = request.app.state.control
    if not control.get_runtime(account_id):
        return {"applied": False, "reason": "挂机号下次启动时生效"}
    try:
        return await control.reload_account_serialized(account_id, actor_id=user["id"])
    except Exception:
        logging.getLogger("xiuxian_multi.system").exception("账号 %s 配置应用失败", account_id)
        return {"applied": False, "error": "运行时重载失败，请从总览重试"}


@router.get("/accounts/{account_id}/status")
async def account_status(request: Request, account_id: int,
                         _user=Depends(account_access)):
    return envelope(await run_in_threadpool(
        request.app.state.control.get_status, account_id))


@router.get("/accounts/{account_id}/events")
async def account_events(request: Request, account_id: int,
                         limit: int = 100, _user=Depends(account_access)):
    limit = min(max(limit, 1), 500)
    rows = await db_call(request, lambda db: [{
        "id": event.id, "kind": event.kind, "summary": event.summary,
        "created_at": event.created_at.isoformat(),
    } for event in db.scalars(select(RuntimeEvent).where(
        RuntimeEvent.account_id == account_id).order_by(
            RuntimeEvent.id.desc()).limit(limit))])
    return envelope(rows)


def _operation_record(operation_id: str, task: asyncio.Task) -> dict:
    if not task.done():
        state, result = "running", None
    elif task.cancelled():
        state, result = "cancelled", None
    elif task.exception():
        state, result = "failed", str(task.exception())
    else:
        outcome = task.result()
        state, result = "success", outcome if isinstance(outcome, str) else None
        if isinstance(outcome, FeatureResult):
            state = {"confirmed": "success", "failed": "failed",
                     "skipped": "skipped", "pending": "pending"}.get(outcome.status, "success")
            result = outcome.message or None
    return {"operation_id": operation_id, "state": state, "result": result,
            "task": getattr(task, "_multi_account_action", "operation")}


@router.get("/accounts/{account_id}/operations")
async def list_account_operations(request: Request, account_id: int,
                                  limit: int = 50,
                                  _user=Depends(account_access)):
    limit = min(max(limit, 1), 200)
    rows = []
    operations = request.app.state.operations
    for operation_id in reversed(operations):
        owner_id, task = operations[operation_id]
        if owner_id == account_id:
            rows.append(_operation_record(operation_id, task))
            if len(rows) == limit:
                break
    return envelope(rows)


@router.post("/accounts/{account_id}/operations")
async def account_operation(request: Request, account_id: int, body: dict,
                            user=Depends(account_access)):
    action = str(body.get("action") or "")
    control = request.app.state.control
    try:
        if action == "start":
            result = await control.start_and_wait(account_id)
            await _record_account_action(request, user, account_id, action)
            return envelope(result)
        if action == "stop":
            await control.stop_account(account_id)
            await _record_account_action(request, user, account_id, action)
            return envelope({"stopped": True})
        if action == "reload":
            result = await control.reload_account_serialized(
                account_id, actor_id=user["id"])
            await _record_account_action(request, user, account_id, action)
            return envelope(result)
        runtime = control.get_runtime(account_id)
        if runtime is None:
            raise HTTPException(status_code=409, detail="账号尚未运行")
        task = _start_operation(runtime, action, body)
        task._multi_account_action = (
            f"feature:{body.get('feature')}" if action == "feature" else action)
        operation_id = secrets.token_urlsafe(18)
        operations = request.app.state.operations
        if len(operations) >= 2000:
            oldest_finished = next((key for key, (_, other_task) in operations.items()
                                    if other_task.done()), None)
            if oldest_finished is not None:
                _, finished = operations.pop(oldest_finished)
                if not finished.cancelled():
                    finished.exception()
        operations[operation_id] = (account_id, task)
        await _record_account_action(request, user, account_id, action)
        return envelope({"operation_id": operation_id, "state": "running"})
    except HTTPException:
        raise
    except (RuntimeError, ValueError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


async def _record_account_action(request: Request, user: dict,
                                 account_id: int, action: str) -> None:
    await db_call(request, lambda db: _audit(
        db, user["id"], "account.operation", account_id,
        {"action": action}))


def _start_operation(runtime, action: str, body: dict):
    enabled = body.get("enabled")
    if action in {"market_monitor", "dual_cultivation", "beichuangong"} \
            and not isinstance(enabled, bool):
        raise ValueError("enabled 必须是布尔值")
    mapping = {
        "daily": runtime.start_daily,
        "nightly": runtime.nightly_check,
        "explore": runtime.explore_secret_realm,
        "herb": runtime.start_herb_listing,
        "market_monitor": lambda: asyncio.create_task(
            runtime.set_market_monitor(enabled)),
        "dual_cultivation": lambda: asyncio.create_task(
            runtime.set_dual_cultivation(enabled)),
        "beichuangong": lambda: asyncio.create_task(
            runtime.set_beichuangong(enabled)),
    }
    if action == "feature":
        return runtime.start_feature(str(body.get("feature") or ""))
    if action in mapping:
        return mapping[action]()
    raise ValueError("未知操作")


@router.get("/accounts/{account_id}/operations/{operation_id}")
async def operation_status(request: Request, account_id: int,
                           operation_id: str, _user=Depends(account_access)):
    operation = request.app.state.operations.get(operation_id)
    if operation is None or operation[0] != account_id:
        raise HTTPException(status_code=404, detail="操作不存在")
    return envelope(_operation_record(operation_id, operation[1]))


@router.post("/accounts/{account_id}/operations/{operation_id}/cancel")
async def cancel_operation(request: Request, account_id: int,
                           operation_id: str, user=Depends(account_access)):
    operation = request.app.state.operations.get(operation_id)
    if operation is None or operation[0] != account_id:
        raise HTTPException(status_code=404, detail="操作不存在")
    task = operation[1]
    if not task.done():
        task.cancel()
    await _record_account_action(request, user, account_id, "cancel")
    return envelope({"operation_id": operation_id, "cancelled": task.cancelled()})


@router.get("/accounts/{account_id}/logs")
async def account_logs(request: Request, account_id: int, limit: int = 100,
                       qq: str | None = None, _user=Depends(account_access)):
    limit = min(max(limit, 1), 500)
    def query(db):
        statement = select(BotLog).where(BotLog.account_id == account_id)
        if qq:
            statement = statement.where(BotLog.qq == qq)
        rows = db.scalars(statement.order_by(BotLog.id.desc()).limit(limit))
        return [{"id": row.id, "qq": row.qq, "level": row.level,
                 "message": row.message,
                 "created_at": row.created_at.isoformat()} for row in rows]
    return envelope(await db_call(request, query))


@router.get("/admin/logs/bots")
async def all_bot_logs(request: Request, limit: int = 100,
                       qq: str | None = None, _admin=Depends(require_admin)):
    limit = min(max(limit, 1), 500)
    def query(db):
        statement = select(BotLog)
        if qq:
            statement = statement.where(BotLog.qq == qq)
        return [{"id": row.id, "account_id": row.account_id,
                 "qq": row.qq, "level": row.level, "message": row.message,
                 "created_at": row.created_at.isoformat()}
                for row in db.scalars(statement.order_by(
                    BotLog.id.desc()).limit(limit))]
    return envelope(await db_call(request, query))


@router.get("/admin/logs/system")
async def system_logs(request: Request, limit: int = 100,
                      _admin=Depends(require_admin)):
    limit = min(max(limit, 1), 500)
    rows = await db_call(request, lambda db: [{
        "id": row.id, "level": row.level, "message": row.message,
        "created_at": row.created_at.isoformat(),
    } for row in db.scalars(select(SystemLog).order_by(
        SystemLog.id.desc()).limit(limit))])
    return envelope(rows)


@router.get("/admin/audit")
async def audit_logs(request: Request, limit: int = 200,
                     _admin=Depends(require_admin)):
    limit = min(max(limit, 1), 500)
    rows = await db_call(request, lambda db: [{
        "id": row.id, "actor_user_id": row.actor_user_id,
        "account_id": row.account_id, "event": row.event,
        "detail": row.detail, "created_at": row.created_at.isoformat(),
    } for row in db.scalars(select(AuditLog).order_by(
        AuditLog.id.desc()).limit(limit))])
    return envelope(rows)


@router.get("/admin/system-settings")
async def system_settings(request: Request, admin=Depends(require_admin)):
    def query(db):
        row = db.get(SystemSetting, 1)
        values = {"bot_log_path": str(DEFAULT_LOG_ROOT),
                  "log_max_bytes": MAX_BYTES, "log_backup_count": BACKUP_COUNT,
                  "log_retention_days": 30, "log_max_total_bytes": 1024 ** 3,
                  "provider_endpoint_allowlist": []}
        for setting in db.scalars(select(SystemSettingValue)):
            value = setting.field_value
            if value is not None and setting.field_name in NUMERIC_SYSTEM_FIELDS:
                value = int(value)
            elif value and setting.field_name == "provider_endpoint_allowlist":
                value = json.loads(value)
            if setting.field_name in SAFE_SYSTEM_FIELDS and value is not None:
                values[setting.field_name] = value
        if "system_log_path" not in values:
            values["system_log_path"] = str(Path(values["bot_log_path"]) / "system")
        return {"version": row.version, "values": values}
    return envelope(await db_call(request, query))


@router.put("/admin/system-settings")
async def save_system_settings(request: Request, body: dict,
                               admin=Depends(require_admin)):
    values = body.get("values")
    if not isinstance(values, dict) or values.keys() - SAFE_SYSTEM_FIELDS:
        raise HTTPException(status_code=422, detail="包含不支持的系统设置")
    try:
        def update(db):
            row = db.scalar(select(SystemSetting).where(
                SystemSetting.id == 1).with_for_update())
            if row.version != int(body.get("version", 0)):
                raise VersionConflict(row.version)
            for name, value in values.items():
                if name.endswith("path"):
                    value = str(value).strip()
                    if not value:
                        raise ConfigError(f"{name} 不能为空")
                elif name == "provider_endpoint_allowlist":
                    if not isinstance(value, list) or any(
                            not isinstance(host, str) or not host.strip()
                            for host in value):
                        raise ConfigError("endpoint allowlist 必须是域名列表")
                    value = sorted({host.strip().lower() for host in value})
                else:
                    value = int(value)
                    bounds = {"log_max_bytes": (1024, 2**30),
                              "log_backup_count": (1, 100),
                              "log_retention_days": (1, 3650),
                              "log_max_total_bytes": (1024, 2**40)}[name]
                    if not bounds[0] <= value <= bounds[1]:
                        raise ConfigError(f"{name} 超出允许范围")
                item = db.get(SystemSettingValue, (1, name))
                serialized = json.dumps(value, ensure_ascii=False) \
                    if isinstance(value, (list, dict)) else str(value)
                if item is None:
                    db.add(SystemSettingValue(setting_id=1, field_name=name,
                                              field_value=serialized))
                else:
                    item.field_value = serialized
            row.version += 1
            row.updated_by = admin["id"]
            _audit(db, admin["id"], "system.settings.save",
                   detail={"fields": sorted(values)})
            return row.version
        version = await db_call(request, update)
        request.app.state.system_config.update(values)
        return envelope({"version": version, "values": values})
    except VersionConflict as error:
        raise HTTPException(status_code=409, detail={
            "message": str(error), "current_version": error.current_version}) from error
    except (ValueError, ConfigError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/admin/users/{user_id}/active")
async def set_user_active(request: Request, user_id: int, body: dict,
                          admin=Depends(require_admin)):
    active = _required_bool(body.get("active"), "active")
    def update(db):
        target = db.get(AppUser, user_id)
        if target is None:
            raise ValueError("用户不存在")
        if target.role == "admin" and not active:
            active_admins = list(db.scalars(select(AppUser).where(
                AppUser.role == "admin", AppUser.is_active.is_(True)
            ).with_for_update()))
            count = len(active_admins)
            if count <= 1:
                raise ValueError("不能禁用最后一个有效管理员")
        target.is_active = active
        if not active:
            db.execute(select(WebSession).where(
                WebSession.user_id == user_id,
                WebSession.revoked_at.is_(None)).with_for_update())
            for session in db.scalars(select(WebSession).where(
                    WebSession.user_id == user_id,
                    WebSession.revoked_at.is_(None))):
                session.revoked_at = datetime.utcnow()
        _audit(db, admin["id"], "user.set_active",
               detail={"user_id": user_id, "active": active})
        return _user_row(target)
    try:
        return envelope(await db_call(request, update))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/admin/users/{user_id}/password")
async def reset_password(request: Request, user_id: int, body: dict,
                         admin=Depends(require_admin)):
    try:
        password_hash = hash_password(str(body.get("password") or ""))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    def update(db):
        target = db.get(AppUser, user_id)
        if target is None:
            raise ValueError("用户不存在")
        target.password_hash = password_hash
        target.must_change_password = True
        for session in db.scalars(select(WebSession).where(
                WebSession.user_id == user_id,
                WebSession.revoked_at.is_(None))):
            session.revoked_at = datetime.utcnow()
        _audit(db, admin["id"], "user.reset_password",
               detail={"user_id": user_id})
    try:
        await db_call(request, update)
        return envelope({"reset": True})
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/admin/users/{user_id}/revoke-sessions")
async def revoke_sessions(request: Request, user_id: int,
                          admin=Depends(require_admin)):
    def update(db):
        rows = list(db.scalars(select(WebSession).where(
            WebSession.user_id == user_id,
            WebSession.revoked_at.is_(None))))
        for row in rows:
            row.revoked_at = datetime.utcnow()
        _audit(db, admin["id"], "user.revoke_sessions",
               detail={"user_id": user_id, "count": len(rows)})
        return len(rows)
    return envelope({"revoked": await db_call(request, update)})


@router.post("/admin/accounts/{account_id}/active")
async def set_account_active(request: Request, account_id: int, body: dict,
                             admin=Depends(require_admin)):
    _required_bool(body.get("enabled"), "enabled")
    return await _update_account(request, account_id, body, admin)


async def _update_account(request: Request, account_id: int, body: dict, user: dict):
    if not body or body.keys() - {"name", "enabled", "auto_start"}:
        raise HTTPException(status_code=422, detail="只可修改名称、启用状态和自动启动")
    if user["role"] != "admin" and body.keys() - {"name"}:
        raise HTTPException(status_code=403, detail="只有管理员可修改启用状态和自动启动")
    changes = dict(body)
    if "name" in changes:
        name = changes["name"]
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100 or "\n" in name or "\r" in name:
            raise HTTPException(status_code=422, detail="档案名称需为 1 到 100 个字符")
        changes["name"] = name.strip()
    for field in changes.keys() & {"enabled", "auto_start"}:
        _required_bool(changes[field], field)

    def update(db):
        account = db.get(BotAccount, account_id)
        if account is None or account.deleted_at is not None:
            raise ValueError("档案不存在")
        for field, value in changes.items():
            setattr(account, field, value)
        _audit(db, user["id"], "account.update", account_id, changes)
        return _account_row(account)
    try:
        result = await request.app.state.control.change_account(
            account_id, stop=changes.get("enabled") is False,
            change=lambda: db_call(request, update))
        return envelope(result)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.delete("/accounts/{account_id}")
@router.delete("/admin/accounts/{account_id}")
async def delete_account(request: Request, account_id: int,
                         admin=Depends(require_admin)):
    try:
        def delete(db):
            account = db.get(BotAccount, account_id)
            if account is None or account.deleted_at is not None:
                raise ValueError("档案不存在")
            owner = db.get(AppUser, account.owner_user_id)
            if owner is not None:
                owner.is_active = False
                for session in db.scalars(select(WebSession).where(
                        WebSession.user_id == owner.id,
                        WebSession.revoked_at.is_(None))):
                    session.revoked_at = datetime.utcnow()
            account.deleted_at = datetime.utcnow()
            account.enabled = False
            _audit(db, admin["id"], "account.delete", account_id)
            return {"deleted": True}
        result = await request.app.state.control.change_account(
            account_id, stop=True,
            change=lambda: db_call(request, delete))
        return envelope(result)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/admin/log-storage")
async def log_storage(request: Request, _admin=Depends(require_admin)):
    from starlette.concurrency import run_in_threadpool
    status = await run_in_threadpool(request.app.state.logs.storage_report)
    return envelope(status)
