# -*- coding: utf-8 -*-
"""ASGI 工厂与 lifespan：数据库就绪检查、机器人生命周期集成。"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from starlette.staticfiles import StaticFiles

from .auth.service import AuthService
from .db.engine import check_and_migrate, create_db_engine, make_session_factory
from .log_setup import setup_web_logging
from .secrets import SecretBox
from .services.config_service import ConfigService
from .services.runtime_control import RuntimeControlService
from .settings import load_settings
from .web import deps  # noqa: F401
from .web.routes_auth import router as auth_router
from .web.routes_pages import router as pages_router
from .web.api import router as api_router

logger = logging.getLogger("xiuxian.web")

BASE_DIR = Path(__file__).resolve().parent.parent


def create_app() -> FastAPI:
    settings = load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # 在 uvicorn 完成 dictConfig 之后重定向 Web 层日志（幂等）：
        # uvicorn 访问/错误日志 + xiuxian.web → log/web/ 子目录，终端只留 bot 日志
        setup_web_logging()
        engine = create_db_engine(settings)
        try:
            check_and_migrate(engine)
        except Exception as error:
            logger.error("数据库不可用或 migration 失败，拒绝启动：%s", error)
            raise RuntimeError(
                f"数据库不可用或 schema 未就绪：{error}") from error
        app.state.engine = engine
        app.state.session_factory = make_session_factory(engine)
        app.state.settings = settings
        app.state.auth = AuthService(settings)
        app.state.config = ConfigService(SecretBox(settings), app.state.auth)
        app.state.control = RuntimeControlService(
            engine, app.state.session_factory, app.state.config)
        app.state.ip_login_failures = {}
        # 按配置决定是否随 Web 服务自动启动机器人（重启/开机自启后无需手动操作）
        try:
            if app.state.control.load_bot_config().get("bot_auto_start"):
                app.state.control.start_bot()
                logger.info("已按配置自动启动机器人（bot_auto_start）")
        except Exception as error:
            # 启动失败不阻断 Web 服务；原因已记录，可到运行控制页手动启动
            logger.error("自动启动机器人失败：%s", error)
        yield
        if app.state.control.runtime is not None:
            await app.state.control.stop_bot()
        engine.dispose()

    app = FastAPI(title="修仙 Web", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    from fastapi.templating import Jinja2Templates
    app.state.templates = Jinja2Templates(
        directory=str(BASE_DIR / "templates"))
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")),
              name="static")

    app.include_router(api_router)
    frontend_dist = BASE_DIR / "frontend" / "dist"
    frontend_index = frontend_dist / "index.html"
    app.mount("/console/assets", StaticFiles(
        directory=str(frontend_dist / "assets"), check_dir=False),
        name="console-assets")

    @app.get("/console", include_in_schema=False)
    @app.get("/console/{frontend_path:path}", include_in_schema=False)
    async def frontend_entry(frontend_path: str = ""):
        if not frontend_index.is_file():
            return JSONResponse({"detail": "前端尚未构建"}, status_code=404)
        return FileResponse(frontend_index)

    app.include_router(auth_router)
    app.include_router(pages_router)

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        if request.url.path.startswith("/api/"):
            detail = exc.detail
            message = detail if isinstance(detail, str) else detail.get(
                "message", "请求失败") if isinstance(detail, dict) else "请求失败"
            return JSONResponse({
                "code": exc.status_code,
                "message": message,
                "data": detail if isinstance(detail, dict) else None,
            }, status_code=exc.status_code, headers=exc.headers)
        if exc.status_code == 403:
            return RedirectResponse("/login", status_code=303)
        if exc.status_code == 303:
            location = (exc.headers or {}).get("Location", "/login")
            return RedirectResponse(location, status_code=303)
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/"):
            return JSONResponse({
                "code": 422,
                "message": "请求参数校验失败",
                "data": exc.errors(),
            }, status_code=422)
        return JSONResponse({"detail": exc.errors()}, status_code=422)

    @app.exception_handler(303)
    async def redirect_handler(request: Request, exc):  # noqa: ANN001
        location = (getattr(exc, "headers", None) or {}).get(
            "Location", "/login")
        return RedirectResponse(location, status_code=303)

    @app.exception_handler(Exception)
    async def unhandled_handler(request: Request, exc: Exception):
        logger.exception("未处理异常（%s %s）", request.method, request.url.path)
        # 不返回 trace/SQL/路径细节
        if request.url.path.startswith("/api/"):
            return JSONResponse({
                "code": 500, "message": "服务器内部错误", "data": None,
            }, status_code=500)
        return RedirectResponse("/?err=服务器内部错误", status_code=303)

    return app


app = create_app()
