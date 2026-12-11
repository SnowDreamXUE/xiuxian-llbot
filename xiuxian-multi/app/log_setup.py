"""Process-level and per-account file logging for the multi-account app."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import RLock


DEFAULT_LOG_ROOT = Path(__file__).resolve().parents[1] / "logs" / "xiuxian-multi"
MAX_BYTES = 10 * 1024 * 1024
BACKUP_COUNT = 5


class AccountLogAdapter(logging.LoggerAdapter):
    def process(self, message, kwargs):
        extra = dict(kwargs.get("extra") or {})
        extra.update(self.extra)
        kwargs["extra"] = extra
        return message, kwargs


class LogManager:
    def __init__(self, root: Path = DEFAULT_LOG_ROOT,
                 max_bytes: int = MAX_BYTES,
                 backup_count: int = BACKUP_COUNT):
        if max_bytes < 1 or backup_count < 1:
            raise ValueError("日志轮转上限和保留份数必须大于 0")
        self.root = Path(root)
        self.max_bytes = max_bytes
        self.backup_count = backup_count
        self._handlers: dict[int, RotatingFileHandler] = {}
        self._lock = RLock()
        self._formatter = logging.Formatter(
            "%(asctime)s %(levelname)s account_id=%(account_id)s "
            "login_qq=%(login_qq)s bot=%(bot_name)s %(name)s %(message)s")

    def setup_system_logger(self) -> logging.Logger:
        path = self.root / "system" / "system.log"
        logger = logging.getLogger("xiuxian_multi.system")
        with self._lock:
            if not any(getattr(handler, "baseFilename", None) == str(path.resolve())
                       for handler in logger.handlers):
                handler = self._make_handler(path)
                handler.setFormatter(logging.Formatter(
                    "%(asctime)s %(levelname)s %(name)s %(message)s"))
                logger.addHandler(handler)
            logger.setLevel(logging.INFO)
            logger.propagate = False
        return logger

    def account_logger(self, account_id: int, login_qq: str,
                       bot_name: str, debug: bool = False) -> AccountLogAdapter:
        if account_id < 1:
            raise ValueError("account_id 必须是正整数")
        logger = logging.getLogger(f"xiuxian_multi.bot.{account_id}")
        with self._lock:
            handler = self._handlers.get(account_id)
            if handler is None:
                handler = self._make_handler(
                    self.root / "bots" / f"{account_id}.log")
                handler.setFormatter(self._formatter)
                self._handlers[account_id] = handler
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

    def _make_handler(self, path: Path) -> RotatingFileHandler:
        path.parent.mkdir(parents=True, exist_ok=True)
        return RotatingFileHandler(path, maxBytes=self.max_bytes,
            backupCount=self.backup_count, encoding="utf-8", delay=True)
