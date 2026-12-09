# -*- coding: utf-8 -*-
"""Controlled runtime operations and process-local operation history."""

import asyncio
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from ...bot.orchestrator import FEATURES
from ...runtime.runtime import OperationBusy
from ..deps import get_db
from .common import request_ip, require_admin, success, verify_session_csrf

router = APIRouter(prefix="/api/operations", tags=["operations"])

ASYNC_ACTIONS = {"start-bot", "stop-bot", "daily", "nightly", "explore", "herb"}
IMMEDIATE_ACTIONS = {
    "market-on", "market-off", "dual-on", "dual-off",
    "beichuangong-on", "beichuangong-off", "reload-config",
}


@router.post("/feature/{key}")
async def run_feature(key: str, request: Request, response: Response,
                      db: Session = Depends(get_db),
                      user=Depends(require_admin)):
    verify_session_csrf(request, user)
    if key not in FEATURES:
        raise HTTPException(status_code=404, detail="功能不存在")
    control = request.app.state.control
    if control.runtime is None:
        raise HTTPException(status_code=409, detail="机器人未运行")
    return _submit(request, response, db, user.username, f"feature:{key}")


@router.post("/{action}")
async def run_operation(action: str, request: Request, response: Response,
                        db: Session = Depends(get_db),
                        user=Depends(require_admin)):
    verify_session_csrf(request, user)
    if action not in ASYNC_ACTIONS | IMMEDIATE_ACTIONS:
        raise HTTPException(status_code=404, detail="操作不存在")
    control = request.app.state.control
    runtime = control.runtime
    ip = request_ip(request)

    if action == "reload-config":
        result = control.reload_configuration(user.username, ip)
        _audit(request, db, user.username, action, "success", result, ip)
        return success(result, "配置已重读")

    if action not in {"start-bot", "stop-bot"} and runtime is None:
        raise HTTPException(status_code=409, detail="机器人未运行")
    if action in {"start-bot", "stop-bot"}:
        if action == "start-bot" and runtime is not None:
            raise HTTPException(status_code=409, detail="机器人已在运行")
        if action == "stop-bot" and runtime is None:
            raise HTTPException(status_code=409, detail="机器人未运行")

    if action in IMMEDIATE_ACTIONS:
        result = await _execute(action, control, runtime, user.username, ip)
        _audit(request, db, user.username, action, "success", result, ip)
        return success(result, "操作已完成")

    return _submit(request, response, db, user.username, action)


def _submit(request: Request, response: Response, db: Session, actor: str, action: str):
    control = request.app.state.control
    runtime = control.runtime
    operations = control.operations
    operation_name = {
        "daily": "每日流程", "nightly": "晚间查漏",
        "explore": "单项功能:realm", "herb": "药材上架",
    }.get(action, action.replace("feature:", "单项功能:", 1))
    active = [item["task"] for item in operations.values()
              if item["status"] in {"queued", "running"}]
    if (action in active or (action == "start-bot" and "stop-bot" in active)
            or (runtime and (runtime._active_operation(operation_name)
                             or (action == "herb" and runtime.bot._herb_listing_active)))):
        raise HTTPException(status_code=409, detail="已有操作进行中")
    operation_id = uuid.uuid4().hex
    now = datetime.now().astimezone().isoformat()
    record = {
        "operation_id": operation_id,
        "task": action,
        "source": "web",
        "submitted_by": actor,
        "submitted_at": now,
        "status": "queued",
        "started_at": None,
        "finished_at": None,
        "result": None,
        "error": None,
    }
    ip = request_ip(request)
    _audit(request, db, actor, action, "accepted", {
        "operation_id": operation_id}, ip)
    operations[operation_id] = record
    response.status_code = 202
    asyncio.create_task(_run_async_action(
        request, operation_id, action, actor, ip))
    return success({"operation_id": operation_id, "status": "queued",
                    "submitted_at": now}, "操作已受理")


@router.get("")
async def list_operations(request: Request, user=Depends(require_admin)):
    operations = list(_operations(request).values())
    operations.sort(key=lambda item: item.get("submitted_at", ""), reverse=True)
    return success({"items": operations})


@router.get("/{operation_id}")
def get_operation(operation_id: str, request: Request,
                  user=Depends(require_admin)):
    operation = _operations(request).get(operation_id)
    if operation is None:
        raise HTTPException(status_code=404, detail="操作记录不存在")
    return success(operation)


def _operations(request: Request) -> dict:
    return request.app.state.control.operations


async def _run_async_action(request: Request, operation_id: str,
                            action: str, actor: str, source_ip: str):
    record = _operations(request)[operation_id]
    record["status"] = "running"
    record["started_at"] = datetime.now().astimezone().isoformat()
    try:
        control = request.app.state.control
        result = await _execute(action, control, control.runtime, actor, source_ip)
        record["result"] = result
        failed = result.get("completed") is False or result.get("status") == "failed"
        record["status"] = "failed" if failed else "success"
        if failed:
            record["error"] = result.get("message") or "操作尚未完成"
        await _write_audit(request, actor, action, record["status"], {
            "operation_id": operation_id, "result": result}, source_ip)
    except asyncio.CancelledError:
        record["status"] = "cancelled"
        record["error"] = "操作已取消"
        await _write_audit(request, actor, action, "cancelled", {
            "operation_id": operation_id}, source_ip)
    except OperationBusy as error:
        record["status"] = "failed"
        record["error"] = str(error)
        await _write_audit(request, actor, action, "rejected", {
            "operation_id": operation_id, "reason": str(error)}, source_ip)
    except Exception as error:
        record["status"] = "failed"
        record["error"] = str(error)
        await _write_audit(request, actor, action, "failure", {
            "operation_id": operation_id, "reason": str(error)}, source_ip)
    finally:
        record["finished_at"] = datetime.now().astimezone().isoformat()


async def _execute(action: str, control, runtime, actor: str, source_ip: str):
    if action.startswith("feature:"):
        key = action.split(":", 1)[1]
        result = await runtime.start_feature(key)
        return {"status": result.status, "message": result.message}
    if action == "start-bot":
        return await control.start_and_wait()
    if action == "stop-bot":
        await control.stop_bot()
        return {"stopped": True}
    if action == "daily":
        return await runtime.start_daily()
    if action == "nightly":
        return await runtime.nightly_check()
    if action == "explore":
        result = await runtime.explore_secret_realm()
        return {"status": result.status, "message": result.message}
    if action == "herb":
        return await runtime.start_herb_listing()
    if action == "market-on":
        return {"result": await runtime.set_market_monitor(True)}
    if action == "market-off":
        return {"result": await runtime.set_market_monitor(False)}
    if action == "dual-on":
        return {"result": await runtime.set_dual_cultivation(True)}
    if action == "dual-off":
        return {"result": await runtime.set_dual_cultivation(False)}
    if action == "beichuangong-on":
        return {"result": await runtime.set_beichuangong(True)}
    if action == "beichuangong-off":
        return {"result": await runtime.set_beichuangong(False)}
    if action == "reload-config":
        return control.reload_configuration(actor, source_ip)
    raise HTTPException(status_code=404, detail="操作不存在")


def _audit(request: Request, db: Session, actor: str, action: str,
           result: str, detail: dict, source_ip: str):
    request.app.state.auth.audit(db, actor, "operation", action,
                                 result, detail, source_ip)
    db.commit()


async def _write_audit(request: Request, actor: str, action: str,
                       result: str, detail: dict, source_ip: str):
    db = request.app.state.session_factory()
    try:
        _audit(request, db, actor, action, result, detail, source_ip)
    finally:
        db.close()
