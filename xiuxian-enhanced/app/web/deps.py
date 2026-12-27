# -*- coding: utf-8 -*-
"""Web 依赖：会话认证、角色授权、CSRF、来源 IP。"""

import secrets

from fastapi import Request


def get_db(request: Request):
    db = request.app.state.session_factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_session_token(request: Request) -> str:
    return request.cookies.get(
        request.app.state.settings.session_cookie_name, "")


def client_ip(request: Request) -> str:
    settings = request.app.state.settings
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


def new_preauth_csrf() -> str:
    return secrets.token_urlsafe(24)
