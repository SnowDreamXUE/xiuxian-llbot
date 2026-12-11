"""Independent FastAPI application entry point."""

from contextlib import asynccontextmanager
import logging
import asyncio

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .db.engine import (DatabaseProcessLock, check_database,
                        acquire_database_process_lock, create_db_engine,
                        make_session_factory)
from .log_setup import LogManager
from .secrets import SecretBox
from .services.config_service import ConfigService
from .services.runtime_control import RuntimeControlService
from .settings import load_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    engine = create_db_engine(settings)
    logs = LogManager(engine=engine)
    system_logger = logs.setup_system_logger()
    process_lock = None
    lock_monitor = None
    control = None
    try:
        process_lock = acquire_database_process_lock(engine, settings.db_name)
        check_database(engine, SecretBox(settings))
        app.state.settings = settings
        app.state.engine = engine
        app.state.session_factory = make_session_factory(engine)
        app.state.logs = logs
        logs.install_account_router()
        app.state.config = ConfigService(SecretBox(settings))
        control = RuntimeControlService(
            engine, app.state.session_factory, app.state.config, logs)
        app.state.control = control
        app.state.process_lock = process_lock
        system_logger.info("xiuxian-multi application started")
        lock_monitor = asyncio.create_task(
            _monitor_database_lock(process_lock, control, app, system_logger))
        await control.start_auto_accounts()
        yield
    finally:
        if lock_monitor is not None:
            lock_monitor.cancel()
            await asyncio.gather(lock_monitor, return_exceptions=True)
        if control is not None:
            try:
                await control.shutdown_all()
            except Exception:
                system_logger.exception("运行时关闭时发生错误")
        system_logger.info("xiuxian-multi application stopped")
        logs.close_all()
        if process_lock is not None:
            try:
                process_lock.release()
            except Exception:
                system_logger.exception("释放数据库进程锁失败")
        engine.dispose()


async def _monitor_database_lock(process_lock: DatabaseProcessLock,
                                 control: RuntimeControlService,
                                 app: FastAPI,
                                 system_logger: logging.Logger) -> None:
    while True:
        await asyncio.sleep(5)
        try:
            await asyncio.to_thread(process_lock.assert_held)
        except Exception:
            app.state.database_lock_lost = True
            system_logger.exception(
                "MySQL 进程锁丢失，正在停止所有账号 runtime")
            await control.shutdown_all()
            return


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
