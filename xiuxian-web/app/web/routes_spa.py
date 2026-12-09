# -*- coding: utf-8 -*-
"""Vue single-page application entry and legacy bookmark redirects."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

router = APIRouter()
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
SPA_PATHS = {
    "", "login", "daily/tasks", "daily/cooldown", "daily/realm",
    "extend/market", "extend/gift", "extend/herb", "captcha",
    "custom-commands", "dual", "users", "audit", "system/connection",
    "system/advanced", "profile", "settings/lists",
}

LEGACY_REDIRECTS = {
    "settings/connection": "/system/connection",
    "settings/tasks": "/daily/tasks",
    "operations": "/",
    "password": "/profile",
    "console": "/",
}


@router.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
async def app_route(path: str):
    path = path.rstrip("/")
    redirect = LEGACY_REDIRECTS.get(path)
    if redirect is not None:
        return RedirectResponse(redirect, status_code=307)
    if path not in SPA_PATHS:
        raise HTTPException(status_code=404, detail="资源不存在")
    index = FRONTEND_DIST / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=404, detail="前端资源未构建")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
