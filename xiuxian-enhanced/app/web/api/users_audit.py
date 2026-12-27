# -*- coding: utf-8 -*-
"""User administration and stable audit pagination endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models.orm import AuditLog, AppUser
from ..deps import get_db
from .common import read_json_object, request_ip, require_admin, success, verify_session_csrf

router = APIRouter(tags=["users", "audit"])


@router.get("/api/users")
def list_users(db: Session = Depends(get_db), user=Depends(require_admin)):
    rows = db.scalars(select(AppUser).order_by(AppUser.id))
    return success({"items": [{
        "id": row.id,
        "username": row.username,
        "role": row.role,
        "is_active": bool(row.is_active),
        "must_change_password": bool(row.must_change_password),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "last_login_at": row.last_login_at.isoformat() if row.last_login_at else None,
    } for row in rows]})


@router.post("/api/users/create")
async def create_user(request: Request, db: Session = Depends(get_db),
                      user=Depends(require_admin)):
    verify_session_csrf(request, user)
    payload = await read_json_object(request)
    try:
        created = request.app.state.auth.create_user(
            db, str(payload.get("username") or ""),
            str(payload.get("password") or ""),
            str(payload.get("role") or "viewer"), must_change=True,
            actor=user.username)
        db.commit()
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(error)) from error
    return success({"id": created.id, "username": created.username}, "用户已创建")


@router.post("/api/users/{user_id}/{action}")
async def update_user(user_id: int, action: str, request: Request,
                      db: Session = Depends(get_db),
                      user=Depends(require_admin)):
    verify_session_csrf(request, user)
    payload = await read_json_object(request)
    auth = request.app.state.auth
    target = auth.get_user_by_id(db, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    if action == "disable" and target.id == user.id:
        raise HTTPException(status_code=422, detail="不能禁用当前账号")
    try:
        if action == "enable":
            auth.set_active(db, user_id, True, user.username)
        elif action == "disable":
            auth.set_active(db, user_id, False, user.username)
        elif action == "role":
            auth.set_role(db, user_id, str(payload.get("role") or ""), user.username)
        elif action == "reset-password":
            auth.reset_password(
                db, user_id, str(payload.get("password") or ""),
                user.username, must_change=True)
        elif action == "revoke-sessions":
            auth.revoke_user_sessions(db, user_id)
            auth.audit(db, user.username, "user.revoke_sessions",
                       target.username, "success", {})
        else:
            raise HTTPException(status_code=404, detail="用户操作不存在")
        db.commit()
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(error)) from error
    return success({}, "用户已更新")


@router.get("/api/audit")
def list_audit(db: Session = Depends(get_db), user=Depends(require_admin),
               page: int = 1, page_size: int = 50,
               event: str = "", result: str = ""):
    if page < 1 or page_size < 1 or page_size > 100:
        raise HTTPException(status_code=422, detail="分页参数超出范围")
    query = select(AuditLog)
    count_query = select(func.count(AuditLog.id))
    if event:
        query = query.where(AuditLog.event == event[:64])
        count_query = count_query.where(AuditLog.event == event[:64])
    if result:
        query = query.where(AuditLog.result == result[:16])
        count_query = count_query.where(AuditLog.result == result[:16])
    total = db.scalar(count_query) or 0
    rows = db.scalars(query.order_by(AuditLog.id.desc())
                      .offset((page - 1) * page_size).limit(page_size))
    items = [{
        "id": row.id,
        "actor": row.actor,
        "event": row.event,
        "target": row.target,
        "result": row.result,
        "source_ip": row.source_ip,
        "detail": row.detail,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    } for row in rows]
    return success({"items": items, "page": page,
                    "page_size": page_size, "total": total})
