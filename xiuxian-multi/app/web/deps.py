"""Authentication, account-scope, and CSRF dependencies for HTTP routes."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Cookie, Depends, Header, HTTPException, Request
from sqlalchemy import select

from ..models.orm import AppUser, BotAccount, WebSession


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _get_user(request: Request, token: str | None) -> dict:
    if not token:
        raise HTTPException(status_code=401, detail="请先登录")
    now = datetime.utcnow()
    with request.app.state.session_factory() as db:
        session = db.scalar(select(WebSession).where(
            WebSession.token_hash == _token_hash(token),
            WebSession.revoked_at.is_(None),
            WebSession.idle_expires_at > now,
            WebSession.absolute_expires_at > now))
        if session is None:
            raise HTTPException(status_code=401, detail="登录已过期")
        user = db.get(AppUser, session.user_id)
        if user is None or not user.is_active:
            session.revoked_at = now
            raise HTTPException(status_code=401, detail="账号不可用")
        if user.must_change_password and request.url.path not in {
                "/api/auth/me", "/api/auth/logout", "/api/auth/password",
                "/api/auth/csrf"}:
            raise HTTPException(status_code=403, detail="请先修改临时密码")
        session.last_seen_at = now
        session.idle_expires_at = min(
            now + timedelta(hours=8), session.absolute_expires_at)
        db.commit()
        return {"id": user.id, "username": user.username, "role": user.role,
                "must_change_password": user.must_change_password,
                "session_id": session.id, "csrf_token": session.csrf_token}


async def current_user(
    request: Request,
    token: Annotated[str | None, Cookie(alias="xiuxian_multi_session")] = None,
) -> dict:
    from starlette.concurrency import run_in_threadpool

    return await run_in_threadpool(_get_user, request, token)


async def csrf_protected(
    request: Request,
    user: Annotated[dict, Depends(current_user)],
    csrf_cookie: Annotated[str | None, Cookie(alias="xiuxian_multi_csrf_preauth")] = None,
    csrf_header: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> dict:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return user
    if not csrf_cookie or not csrf_header or not secrets.compare_digest(
            csrf_cookie, csrf_header) or not secrets.compare_digest(
                csrf_cookie, user["csrf_token"]):
        raise HTTPException(status_code=403, detail="CSRF 校验失败")
    return user


async def require_admin(user: Annotated[dict, Depends(csrf_protected)]) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=404, detail="资源不存在")
    return user


async def account_access(
    account_id: int,
    request: Request,
    user: Annotated[dict, Depends(csrf_protected)],
) -> dict:
    from starlette.concurrency import run_in_threadpool

    def owns_account() -> bool:
        with request.app.state.session_factory() as db:
            account = db.get(BotAccount, account_id)
            return bool(account and account.deleted_at is None and (
                user["role"] == "admin" or account.owner_user_id == user["id"]))

    if not await run_in_threadpool(owns_account):
        raise HTTPException(status_code=404, detail="档案不存在")
    return user


async def admin_or_account_owner(
    account_id: int,
    request: Request,
    user: Annotated[dict, Depends(csrf_protected)],
) -> dict:
    return await account_access(account_id, request, user)


__all__ = ["account_access", "admin_or_account_owner", "csrf_protected",
           "current_user", "require_admin"]
