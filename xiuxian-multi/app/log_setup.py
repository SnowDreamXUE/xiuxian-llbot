"""Process-level and per-account file logging for the multi-account app."""

import logging
import gzip
import queue
import re
import shutil
from logging.handlers import RotatingFileHandler
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import Path
from threading import RLock, Thread


DEFAULT_LOG_ROOT = Path(__file__).resolve().parents[1] / "logs" / "xiuxian-multi"
MAX_BYTES = 10 * 1024 * 1024
BACKUP_COUNT = 5
_ACCOUNT_CONTEXT = ContextVar("xiuxian_multi_account_log_context", default=None)
_SECRET_PATTERN = re.compile(
    r"(?i)(access[_ -]?token|api[_ -]?key|authorization)"
    r"(\s*[=:]\s*)([^\s,;]+)")


def _redact_message(message: str) -> str:
    return _SECRET_PATTERN.sub(r"\1\2[redacted]", message)


@contextmanager
def account_log_context(account_id: int, login_qq: str, bot_name: str):
    token = _ACCOUNT_CONTEXT.set({
        "account_id": account_id,
        "login_qq": str(login_qq),
        "bot_name": str(bot_name).replace("\n", " ")[:100],
    })
    try:
        yield
    finally:
        _ACCOUNT_CONTEXT.reset(token)


def current_account_id() -> int | None:
    context = _ACCOUNT_CONTEXT.get()
    return context["account_id"] if context else None


class _AccountLogRouter(logging.Handler):
    def __init__(self, manager):
        super().__init__()
        self.manager = manager

    def emit(self, record):
        context = _ACCOUNT_CONTEXT.get()
        if context is None:
            return
        if record.levelno < logging.INFO and not self.manager._debug.get(
                context["account_id"], False):
            return
        for key, value in context.items():
            setattr(record, key, value)
        self.manager._account_handler(context["account_id"]).handle(record)


class _QueuedRotatingFileHandler(RotatingFileHandler):
    def __init__(self, *args, writer=None, log_type="system",
                 account_id=None, manager=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.writer = writer
        self.log_type = log_type
        self.account_id = account_id
        self.manager = manager
        self.namer = self._archive_name
        self.rotator = self._compress_archive

    @staticmethod
    def _archive_name(path: str) -> str:
        return path + ".gz"

    @staticmethod
    def _compress_archive(source: str, destination: str) -> None:
        with open(source, "rb") as original, gzip.open(destination, "wb") as archive:
            shutil.copyfileobj(original, archive)
        Path(source).unlink()

    def doRollover(self):
        super().doRollover()
        if self.manager is not None:
            self.manager.cleanup_files()

    def emit(self, record):
        safe_record = logging.makeLogRecord(record.__dict__)
        account_id = (self.account_id if self.account_id is not None
                      else getattr(safe_record, "account_id", None))
        message = record.getMessage()
        safe_record.msg = (self.manager.redact(account_id, message)
                           if self.manager is not None
                           else _redact_message(message))
        safe_record.args = ()
        if self.writer is not None:
            self.writer.enqueue(
                self.log_type,
                self.account_id if self.account_id is not None
                else getattr(safe_record, "account_id", None),
                getattr(safe_record, "login_qq", None),
                safe_record.levelname, safe_record.getMessage(),
                datetime.fromtimestamp(safe_record.created))
        super().emit(safe_record)


class DatabaseLogWriter:
    """Bounded, non-blocking queue for structured bot and system logs."""

    def __init__(self, engine, queue_size: int = 5000,
                 retention_days: int = 30):
        if queue_size < 1 or retention_days < 1:
            raise ValueError("日志队列容量和保留天数必须大于 0")
        self.engine = engine
        self.retention_days = retention_days
        self._queue: queue.Queue = queue.Queue(maxsize=queue_size)
        self._sentinel = object()
        self.dropped_count = 0
        self.failure_count = 0
        self._lock = RLock()
        self._thread = Thread(target=self._run, name="multi-log-writer",
                              daemon=True)
        self._thread.start()

    def enqueue(self, log_type: str, account_id: int | None,
                login_qq: str | None, level: str, message: str,
                created_at: datetime) -> None:
        clean_message = _redact_message(message)
        item = (log_type, account_id, str(login_qq or "")[:16],
                str(level)[:16], clean_message[:8000], created_at)
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            with self._lock:
                self.dropped_count += 1

    def close(self, timeout: float = 10) -> None:
        self._queue.join()
        self._queue.put(self._sentinel)
        self._thread.join(timeout)

    def status(self) -> dict:
        with self._lock:
            return {"queued": self._queue.qsize(),
                    "dropped": self.dropped_count,
                    "failures": self.failure_count}

    def _run(self) -> None:
        last_cleanup = 0.0
        while True:
            try:
                item = self._queue.get(timeout=5)
            except queue.Empty:
                item = None
            if item is self._sentinel:
                self._queue.task_done()
                return
            if item is not None:
                try:
                    self._write(item)
                except Exception:
                    with self._lock:
                        self.failure_count += 1
                finally:
                    self._queue.task_done()
            now = __import__("time").monotonic()
            if now - last_cleanup >= 86400:
                try:
                    self._cleanup()
                except Exception:
                    with self._lock:
                        self.failure_count += 1
                last_cleanup = now

    def _write(self, item) -> None:
        log_type, account_id, qq, level, message, created_at = item
        if log_type == "bot":
            statement = (
                "INSERT INTO bot_logs "
                "(account_id, qq, level, message, created_at) "
                "VALUES (:account_id, :qq, :level, :message, :created_at)")
            parameters = {"account_id": account_id, "qq": qq or None,
                          "level": level, "message": message,
                          "created_at": created_at}
        else:
            statement = (
                "INSERT INTO system_logs (level, message, created_at) "
                "VALUES (:level, :message, :created_at)")
            parameters = {"level": level, "message": message,
                          "created_at": created_at}
        from sqlalchemy import text
        with self.engine.begin() as connection:
            connection.execute(text(statement), parameters)

    def _cleanup(self) -> None:
        from sqlalchemy import text
        cutoff = datetime.now() - timedelta(days=self.retention_days)
        with self.engine.begin() as connection:
            for table in ("bot_logs", "system_logs", "runtime_events"):
                connection.execute(text(
                    f"DELETE FROM {table} WHERE created_at < :cutoff"),
                    {"cutoff": cutoff})


class AccountLogAdapter(logging.LoggerAdapter):
    def process(self, message, kwargs):
        extra = dict(kwargs.get("extra") or {})
        extra.update(self.extra)
        kwargs["extra"] = extra
        return message, kwargs


class LogManager:
    def __init__(self, root: Path = DEFAULT_LOG_ROOT,
                 max_bytes: int = MAX_BYTES,
                 backup_count: int = BACKUP_COUNT,
                 engine=None, retention_days: int = 30,
                 max_total_bytes: int = 1024 * 1024 * 1024,
                 system_root: Path | None = None):
        if max_bytes < 1 or backup_count < 1 or retention_days < 1 \
                or max_total_bytes < 1:
            raise ValueError("日志上限、保留份数、天数和目录容量必须大于 0")
        self.root = Path(root)
        self.system_root = Path(system_root) if system_root else self.root / "system"
        self.max_bytes = max_bytes
        self.backup_count = backup_count
        self.retention_days = retention_days
        self.max_total_bytes = max_total_bytes
        self._handlers: dict[int, RotatingFileHandler] = {}
        self._debug: dict[int, bool] = {}
        self._secrets: dict[int, set[str]] = {}
        self._lock = RLock()
        self._router = None
        self.writer = (DatabaseLogWriter(engine, retention_days=retention_days)
                       if engine is not None else None)
        self._formatter = logging.Formatter(
            "%(asctime)s %(levelname)s account_id=%(account_id)s "
            "login_qq=%(login_qq)s bot=%(bot_name)s %(name)s %(message)s")

    def setup_system_logger(self) -> logging.Logger:
        path = self.system_root / "system.log"
        logger = logging.getLogger("xiuxian_multi.system")
        with self._lock:
            if not any(getattr(handler, "baseFilename", None) == str(path.resolve())
                       for handler in logger.handlers):
                handler = self._make_handler(path, log_type="system")
                handler.setFormatter(logging.Formatter(
                    "%(asctime)s %(levelname)s %(name)s %(message)s"))
                logger.addHandler(handler)
            logger.setLevel(logging.INFO)
            logger.propagate = False
        return logger

    def install_account_router(self) -> None:
        logger = logging.getLogger("xiuxian")
        with self._lock:
            if self._router is None:
                self._router = _AccountLogRouter(self)
                logger.addHandler(self._router)
            logger.setLevel(logging.DEBUG)
        self.cleanup_files()

    def set_account_debug(self, account_id: int, enabled: bool) -> None:
        with self._lock:
            self._debug[account_id] = bool(enabled)

    def register_secrets(self, account_id: int, values) -> None:
        secrets = {str(value) for value in values
                   if value is not None and len(str(value)) >= 4}
        with self._lock:
            self._secrets[account_id] = secrets

    def redact(self, account_id: int | None, message: str) -> str:
        safe_message = _redact_message(message)
        if account_id is None:
            return safe_message
        for secret in self._secrets.get(account_id, ()):
            safe_message = safe_message.replace(secret, "[redacted]")
        return safe_message

    def account_logger(self, account_id: int, login_qq: str,
                       bot_name: str, debug: bool = False) -> AccountLogAdapter:
        if account_id < 1:
            raise ValueError("account_id 必须是正整数")
        logger = logging.getLogger(f"xiuxian_multi.bot.{account_id}")
        with self._lock:
            self._debug[account_id] = debug
            handler = self._account_handler(account_id)
            if handler not in logger.handlers:
                logger.addHandler(handler)
            logger.setLevel(logging.DEBUG if debug else logging.INFO)
            logger.propagate = False
        return AccountLogAdapter(logger, {
            "account_id": account_id,
            "login_qq": str(login_qq),
            "bot_name": str(bot_name).replace("\n", " ")[:100],
        })

    def close_account(self, account_id: int) -> None:
        with self._lock:
            handler = self._handlers.pop(account_id, None)
            self._debug.pop(account_id, None)
            self._secrets.pop(account_id, None)
            if handler is None:
                return
            logger = logging.getLogger(f"xiuxian_multi.bot.{account_id}")
            logger.removeHandler(handler)
            handler.close()

    def close_all(self) -> None:
        with self._lock:
            account_ids = list(self._handlers)
            for account_id in account_ids:
                self.close_account(account_id)
            logger = logging.getLogger("xiuxian_multi.system")
            for handler in list(logger.handlers):
                if isinstance(handler, RotatingFileHandler):
                    logger.removeHandler(handler)
                    handler.close()
            if self._router is not None:
                logging.getLogger("xiuxian").removeHandler(self._router)
                self._router.close()
                self._router = None
            if self.writer is not None:
                self.writer.close()
                self.writer = None

    def storage_status(self) -> dict:
        return (self.writer.status() if self.writer is not None else
                {"queued": 0, "dropped": 0, "failures": 0})

    def _storage_roots(self) -> set[Path]:
        bot_root, system_root = self.root.resolve(), self.system_root.resolve()
        if bot_root in system_root.parents:
            return {bot_root}
        if system_root in bot_root.parents:
            return {system_root}
        return {bot_root, system_root}

    def storage_report(self) -> dict:
        writer_status = self.storage_status()
        disk_bytes = 0
        for root in self._storage_roots():
            for path in root.rglob("*"):
                if path.is_file():
                    try:
                        disk_bytes += path.stat().st_size
                    except OSError:
                        continue
        return {**writer_status, "disk_bytes": disk_bytes,
                "bot_log_path": str(self.root),
                "system_log_path": str(self.system_root)}

    def cleanup_files(self) -> None:
        """Remove expired archives and oldest archives beyond the total cap."""
        cutoff = datetime.now().timestamp() - self.retention_days * 86400
        archives = []
        roots = self._storage_roots()
        with self._lock:
            for root in roots:
                for path in root.rglob("*.gz"):
                    try:
                        stat = path.stat()
                    except OSError:
                        continue
                    if stat.st_mtime < cutoff:
                        try:
                            path.unlink()
                        except OSError:
                            continue
                    else:
                        archives.append((stat.st_mtime, stat.st_size, path))
            total_size = 0
            for root in roots:
                for path in root.rglob("*"):
                    if path.is_file():
                        try:
                            total_size += path.stat().st_size
                        except OSError:
                            pass
            for _modified, size, path in sorted(archives):
                if total_size <= self.max_total_bytes:
                    break
                try:
                    path.unlink()
                except OSError:
                    continue
                total_size -= size

    def _make_handler(self, path: Path, log_type: str = "bot",
                      account_id: int | None = None) -> RotatingFileHandler:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = _QueuedRotatingFileHandler(
            path, maxBytes=self.max_bytes, backupCount=self.backup_count,
            encoding="utf-8", delay=True, writer=self.writer,
            log_type=log_type, account_id=account_id, manager=self)
        handler.setFormatter(self._formatter)
        return handler

    def _account_handler(self, account_id: int) -> RotatingFileHandler:
        with self._lock:
            handler = self._handlers.get(account_id)
            if handler is None:
                handler = self._make_handler(
                    self.root / "bots" / f"{account_id}.log",
                    log_type="bot", account_id=account_id)
                self._handlers[account_id] = handler
            return handler
