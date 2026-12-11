"""Independent FastAPI application entry point."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .db.engine import (check_database,
                        create_db_engine, make_session_factory)
from .log_setup import LogManager
from .secrets import SecretBox
from .settings import load_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    engine = create_db_engine(settings)
    logs = LogManager()
    system_logger = logs.setup_system_logger()
    try:
        check_database(engine, SecretBox(settings))
        app.state.settings = settings
        app.state.engine = engine
        app.state.session_factory = make_session_factory(engine)
        app.state.logs = logs
        system_logger.info("xiuxian-multi application started")
        yield
    finally:
        system_logger.info("xiuxian-multi application stopped")
        logs.close_all()
        engine.dispose()


app = FastAPI(title="修仙多账号控制台", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/api/health")
def health():
    return JSONResponse({"ok": True, "product": "xiuxian-multi"})


FRONTEND_DIST = __import__("pathlib").Path(__file__).resolve().parents[1] / "webui"
if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"),
              name="frontend-assets")


@app.get("/{path:path}")
def spa(path: str):
    index = FRONTEND_DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    return JSONResponse({"message": "前端尚未构建，请运行 npm run build"},
                        status_code=503)
