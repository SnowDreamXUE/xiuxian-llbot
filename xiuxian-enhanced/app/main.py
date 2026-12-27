# -*- coding: utf-8 -*-
"""ASGI 工厂与 lifespan：数据库就绪检查、机器人生命周期集成。"""

import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles

from .auth.service import AuthService
from . import __version__
from .db.engine import check_and_migrate, create_db_engine, make_session_factory
from .log_setup import setup_web_logging
from .secrets import SecretBox
from .services.config_service import ConfigService
from .services.runtime_control import RuntimeControlService
from .settings import load_settings
from .web.api import router as api_router
from .web.routes_spa import FRONTEND_DIST, router as spa_router

logger = logging.getLogger("xiuxian.web")


def create_app() -> FastAPI:
    settings = load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # 在 uvicorn 完成 dictConfig 之后重定向 Web 层日志（幂等）：
        # uvicorn 访问/错误日志 + xiuxian.web → log/web/ 子目录，终端只留 bot 日志
        setup_web_logging()
        logger.info("xiuxian-enhanced 版本 %s 启动", __version__)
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

    app.include_router(api_router)
    assets = FRONTEND_DIST / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="frontend-assets")
    app.include_router(spa_router)

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException):
        if _is_api(request):
            detail = exc.detail
            message = detail if isinstance(detail, str) else detail.get(
                "message", "请求失败") if isinstance(detail, dict) else "请求失败"
            return JSONResponse({
                "code": detail.get("code", exc.status_code) if isinstance(detail, dict)
                else exc.status_code,
                "message": message,
                "data": detail if isinstance(detail, dict) else None,
            }, status_code=exc.status_code, headers=exc.headers)
        return await http_exception_handler(request, exc)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        if _is_api(request):
            return JSONResponse({
                "code": 422,
                "message": "请求参数校验失败",
                "data": [{"field": error["loc"], "message": error["msg"]}
                         for error in exc.errors()],
            }, status_code=422)
        return await request_validation_exception_handler(request, exc)

    @app.exception_handler(Exception)
    async def unhandled_handler(request: Request, exc: Exception):
        logger.exception("未处理异常（%s %s）", request.method, request.url.path)
        # 不返回 trace/SQL/路径细节
        if _is_api(request):
            return JSONResponse({
                "code": 500, "message": "服务器内部错误", "data": None,
            }, status_code=500)
        return JSONResponse({"detail": "服务器内部错误"}, status_code=500)

    return app


def _is_api(request: Request) -> bool:
    path = request.url.path
    return path == "/api" or path.startswith("/api/")


app = create_app()
