# -*- coding: utf-8 -*-
"""Shared JSON response, request, authentication and CSRF helpers."""

import secrets

from fastapi import HTTPException, Request

from ..deps import client_ip, get_session_token, new_preauth_csrf


def success(data=None, message: str = "ok", code: int = 0):
    return {"code": code, "message": message, "data": data}


async def read_json_object(request: Request) -> dict:
    try:
        payload = await request.json()
    except Exception as error:
        raise HTTPException(status_code=422, detail="请求体必须是 JSON") from error
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="请求体必须是 JSON 对象")
    return payload


def current_user(request: Request):
    db = request.app.state.session_factory()
    try:
        resolved = request.app.state.auth.resolve_session(
            db, get_session_token(request))
        if resolved is not None:
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    if resolved is None:
        raise HTTPException(status_code=401, detail="未登录")
    user, session = resolved
    request.state.session_row = session
    if user.must_change_password and request.url.path not in {
            "/api/auth/me", "/api/auth/csrf", "/api/auth/password",
            "/api/auth/logout"}:
        raise HTTPException(status_code=403, detail={
            "code": "password_required", "message": "请先修改临时密码",
        })
    return user


def require_admin(request: Request):
    user = current_user(request)
    if user.role != "admin":
        raise HTTPException(status_code=403, detail={
            "code": "forbidden", "message": "需要管理员权限",
        })
    return user


def verify_session_csrf(request: Request, user) -> None:
    token = request.headers.get("x-csrf-token", "")
    _verify_csrf(token, request.state.session_row.csrf_token)


def verify_preauth_csrf(request: Request) -> None:
    cookie = request.cookies.get("xiuxian_csrf_preauth", "")
    token = request.headers.get("x-csrf-token", "")
    _verify_csrf(token, cookie)


def _verify_csrf(token: str, expected: str) -> None:
    if not token or not expected or not secrets.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(status_code=403, detail={
            "code": "csrf_failed", "message": "CSRF 校验失败",
        })


def request_ip(request: Request) -> str:
    return client_ip(request)


def new_csrf_token() -> str:
    return new_preauth_csrf()
