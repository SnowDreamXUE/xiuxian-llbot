# -*- coding: utf-8 -*-
"""Session and personal account JSON endpoints."""

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from ...db.engine import record_runtime_event
from ..deps import get_session_token
from .common import (
    current_user, new_csrf_token, read_json_object, request_ip, success,
    verify_preauth_csrf, verify_session_csrf,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/csrf")
def get_csrf(request: Request):
    try:
        user = current_user(request)
    except HTTPException as error:
        if error.status_code != 401:
            raise
        token = new_csrf_token()
        response = JSONResponse(success({"token": token}))
        response.set_cookie(
            "xiuxian_csrf_preauth", token, httponly=True,
            samesite="lax", max_age=1800)
        return response
    return success({"token": request.state.session_row.csrf_token,
                    "username": user.username})


@router.post("/login")
async def login(request: Request):
    verify_preauth_csrf(request)
    payload = await read_json_object(request)
    username = str(payload.get("username") or "")
    password = str(payload.get("password") or "")
    auth = request.app.state.auth
    ip = request_ip(request)
    failures = request.app.state.ip_login_failures
    now = time.monotonic()
    recent = [stamp for stamp in failures.get(ip, []) if now - stamp < 600]
    if len(recent) >= 10:
        raise HTTPException(status_code=429, detail="失败次数过多，请稍后再试")

    db = request.app.state.session_factory()
    try:
        try:
            user = auth.login(db, username, password, ip)
        except ValueError as error:
            # login() changes the account lockout state and writes failure audit.
            db.commit()
            recent.append(now)
            failures[ip] = recent
            raise HTTPException(status_code=401, detail=str(error)) from error

        failures.pop(ip, None)
        token, _ = auth.create_session(db, user)
        db.commit()
        auth.audit(db, user.username, "login", None, "success", {}, ip)
        db.commit()
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    record_runtime_event(request.app.state.engine, "auth",
                         f"登录成功：{user.username}")
    response = JSONResponse(success({"user": _user_data(user)}))
    response.set_cookie(
        request.app.state.settings.session_cookie_name, token,
        httponly=True, samesite="lax",
        secure=request.app.state.settings.environment == "production",
        max_age=request.app.state.settings.session_absolute_seconds)
    response.delete_cookie("xiuxian_csrf_preauth")
    return response


@router.post("/logout")
def logout(request: Request, user=Depends(current_user)):
    verify_session_csrf(request, user)
    db = request.app.state.session_factory()
    try:
        token = get_session_token(request)
        request.app.state.auth.revoke_session(db, token)
        request.app.state.auth.audit(
            db, user.username, "logout", None, "success", {}, request_ip(request))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    response = JSONResponse(success({}))
    response.delete_cookie(request.app.state.settings.session_cookie_name)
    return response


@router.get("/me")
def me(request: Request, user=Depends(current_user)):
    return success(_user_data(user))


@router.post("/password")
async def change_password(request: Request, user=Depends(current_user)):
    verify_session_csrf(request, user)
    payload = await read_json_object(request)
    old_password = str(payload.get("old_password") or "")
    new_password = str(payload.get("new_password") or "")
    confirm_password = str(payload.get("confirm_password") or "")
    if new_password != confirm_password:
        raise HTTPException(status_code=422, detail="两次输入的新密码不一致")

    db = request.app.state.session_factory()
    try:
        db_user = request.app.state.auth.get_user(db, user.username)
        try:
            request.app.state.auth.change_own_password(
                db, db_user, old_password, new_password)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        db.commit()
        return success({"must_change_password": False}, "密码已修改")
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _user_data(user) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "must_change_password": bool(user.must_change_password),
    }
