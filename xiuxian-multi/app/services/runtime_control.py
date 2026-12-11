"""Lifecycle registry for independent per-account bot runtimes."""

import asyncio
import logging

from sqlalchemy import insert, select

from ..log_setup import LogManager
from ..models.orm import (AccountCaptchaSetting, BotAccount, RuntimeEvent)
from ..runtime.runtime import BotRuntime, OperationBusy
from .config_service import ConfigService


logger = logging.getLogger("xiuxian_multi.system")


class RuntimeAlreadyRunning(RuntimeError):
    pass


class RuntimeControlService:
    def __init__(self, engine, session_factory, config: ConfigService,
                 logs: LogManager, runtime_factory=BotRuntime):
        self.engine = engine
        self.session_factory = session_factory
        self.config = config
        self.logs = logs
        self.runtime_factory = runtime_factory
        self.runtimes: dict[int, BotRuntime] = {}
        self.stopping_accounts: set[int] = set()
        self._lifecycle_locks: dict[int, asyncio.Lock] = {}

    def _account_lock(self, account_id: int) -> asyncio.Lock:
        lock = self._lifecycle_locks.get(account_id)
        if lock is None:
            lock = asyncio.Lock()
            self._lifecycle_locks[account_id] = lock
        return lock

    async def start_account(self, account_id: int) -> BotRuntime:
        async with self._account_lock(account_id):
            existing = self.runtimes.get(account_id)
            if existing is not None and not existing._stopped:
                raise RuntimeAlreadyRunning(
                    f"账号 {account_id} 已经启动或正在启动")
            cfg = await asyncio.to_thread(self._load_account_config, account_id)
            if not cfg["account_enabled"]:
                raise RuntimeError(f"账号 {account_id} 已禁用，不能启动")
            for other_id, runtime in self.runtimes.items():
                if (other_id != account_id and not runtime._stopped
                        and str(runtime.cfg.get("self_qq")) == str(cfg["self_qq"])):
                    raise RuntimeError(
                        f"登录 QQ {cfg['self_qq']} 已由账号 {other_id} 使用")
            runtime = self.runtime_factory(
                account_id, cfg, self.logs,
                on_event=lambda kind, summary: self._record_event(
                    account_id, kind, summary))
            self.runtimes[account_id] = runtime
            try:
                await runtime.start()
            except BaseException:
                self.runtimes.pop(account_id, None)
                await runtime.shutdown()
                raise
            return runtime

    async def start_and_wait(self, account_id: int) -> dict:
        runtime = await self.start_account(account_id)
        try:
            await asyncio.wait_for(
                runtime.bot.client.ready.wait(),
                timeout=float(runtime.cfg.get("api_timeout", 15)))
        except TimeoutError:
            error = runtime.bot.client.last_error
            return {"completed": False,
                    "message": error or "OneBot 身份校验超时，账号仍在后台重连"}
        return {"completed": True}

    async def stop_account(self, account_id: int) -> None:
        async with self._account_lock(account_id):
            await self._stop_runtime(account_id)

    async def change_account(self, account_id: int, *, stop: bool, change):
        async with self._account_lock(account_id):
            if stop:
                await self._stop_runtime(account_id)
            return await change()

    async def _stop_runtime(self, account_id: int) -> None:
        runtime = self.runtimes.get(account_id)
        if runtime is None:
            return
        self.stopping_accounts.add(account_id)
        try:
            await runtime.shutdown()
        except Exception:
            logger.exception("停止账号 runtime 失败，保留运行时注册")
            raise
        else:
            self.runtimes.pop(account_id, None)
        finally:
            self.stopping_accounts.discard(account_id)

    def reload_account(self, account_id: int, actor_id: int | None = None,
                       source_ip: str | None = None) -> dict:
        runtime = self.runtimes.get(account_id)
        if runtime is None:
            return {"applied": False, "reason": "账号未运行"}
        new_config = self._load_account_config(account_id)
        return self._apply_config(runtime, new_config)

    async def reload_account_serialized(self, account_id: int,
                                       actor_id: int | None = None,
                                       source_ip: str | None = None) -> dict:
        async with self._account_lock(account_id):
            runtime = self.runtimes.get(account_id)
            if runtime is None:
                return {"applied": False, "reason": "账号未运行"}
            new_config = await asyncio.to_thread(
                self._load_account_config, account_id)
            return self._apply_config(runtime, new_config)

    async def reload_provider_scope(self, scope: str,
                                   account_id: int | None = None) -> list[dict]:
        if scope == "account":
            targets = [account_id] if account_id is not None else []
        elif scope == "system":
            targets = await asyncio.to_thread(self._default_provider_accounts)
        else:
            raise ValueError("Provider scope must be system or account")
        results = []
        for target_id in targets:
            if target_id not in self.runtimes:
                continue
            try:
                result = await self.reload_account_serialized(target_id)
                results.append({"account_id": target_id, "applied": True,
                                "result": result})
            except Exception as error:
                logger.exception("账号 %s Provider 热更新失败", target_id)
                results.append({"account_id": target_id, "applied": False,
                                "error": "账号 Provider 热更新失败"})
        return results

    def get_runtime(self, account_id: int) -> BotRuntime | None:
        return self.runtimes.get(account_id)

    def get_status(self, account_id: int) -> dict:
        runtime = self.runtimes.get(account_id)
        if runtime is None:
            with self.session_factory() as db:
                account = db.get(BotAccount, account_id)
                if account is None or account.deleted_at is not None:
                    raise ValueError("账号不存在")
                config = self.config.get_account_config(db, account_id)
                captcha = db.get(AccountCaptchaSetting, account_id)
                return {"account_id": account_id, "name": account.name,
                        "self_qq": account.login_qq, "online": False,
                        "state": "stopping" if account_id in self.stopping_accounts
                        else "stopped", "enabled": bool(account.enabled),
                        "ws_url": config.get("ws_url"),
                        "group_id": config.get("group_id"),
                        "runtime_switches": {
                            "market_monitor": bool(config.get("market_monitor")),
                            "dual_cultivation": bool(config.get("dual_cultivation")),
                            "beichuangong": bool(config.get("task_beichuangong_enabled")),
                        },
                        "captcha_ai_enabled": bool(captcha and captcha.enabled),
                        "captcha_provider_mode": captcha.provider_mode if captcha else "custom",
                        "captcha_provider_available": self.config.provider_availability(db, account_id).get(
                            f"{captcha.provider_mode}_available", False) if captcha else False,
                        "recent_errors": [], "log_storage": self.logs.storage_status()}
        status = runtime.get_status()
        status.update({"account_id": account_id,
                       "name": runtime.cfg.get("bot_name", ""),
                       "enabled": runtime.cfg.get("account_enabled", True),
                       "state": self._runtime_state(runtime),
                       "log_storage": self.logs.storage_status()})
        return status

    def _default_provider_accounts(self) -> list[int]:
        with self.session_factory() as db:
            return list(db.scalars(select(
                AccountCaptchaSetting.account_id).where(
                    AccountCaptchaSetting.provider_mode == "default")))

    def list_statuses(self) -> list[dict]:
        with self.session_factory() as db:
            accounts = list(db.scalars(select(BotAccount).where(
                BotAccount.deleted_at.is_(None)).order_by(BotAccount.id)))
        return [self.get_status(account.id) for account in accounts]

    async def start_auto_accounts(self) -> list[dict]:
        account_ids = await asyncio.to_thread(self._auto_start_account_ids)
        results = []
        for account_id in account_ids:
            try:
                await self.start_account(account_id)
                results.append({"account_id": account_id, "started": True})
            except Exception as error:
                logger.exception("自动启动账号 %s 失败", account_id)
                results.append({"account_id": account_id, "started": False,
                                "error": str(error)[:300]})
        return results

    async def shutdown_all(self) -> None:
        account_ids = list(self.runtimes)
        results = await asyncio.gather(*(
            self.stop_account(account_id) for account_id in account_ids),
            return_exceptions=True)
        errors = [result for result in results if isinstance(result, Exception)]
        if errors:
            raise RuntimeError(f"{len(errors)} 个账号 runtime 未能正常关闭")

    @staticmethod
    def _runtime_state(runtime: BotRuntime) -> str:
        client = runtime.bot.client
        if runtime._stopped:
            return "stopped"
        if client.ready.is_set():
            return "online"
        if client.last_error:
            return "error"
        if client.connected.is_set():
            return "verifying"
        return "connecting"

    def _load_account_config(self, account_id: int) -> dict:
        with self.session_factory() as db:
            return self.config.load_bot_config(db, account_id)

    def _auto_start_account_ids(self) -> list[int]:
        with self.session_factory() as db:
            return list(db.scalars(select(BotAccount.id).where(
                BotAccount.deleted_at.is_(None), BotAccount.enabled.is_(True),
                BotAccount.auto_start.is_(True)).order_by(BotAccount.id)))

    @staticmethod
    def _apply_config(runtime: BotRuntime, new_config: dict) -> dict:
        old_config = runtime.cfg
        changed = [key for key, value in new_config.items()
                   if not key.startswith("_") and old_config.get(key) != value]
        secrets_changed = [key for key in changed if key == "access_token"]
        result = runtime.apply_config(new_config, changed, secrets_changed)
        result.update({"applied": True, "changed": changed})
        return result

    def _record_event(self, account_id: int, kind: str, summary: str) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self._record_event_sync(account_id, kind, summary)
        else:
            loop.create_task(asyncio.to_thread(
                self._record_event_sync, account_id, kind, summary))

    def _record_event_sync(self, account_id: int, kind: str,
                           summary: str) -> None:
        try:
            with self.engine.begin() as connection:
                connection.execute(insert(RuntimeEvent).values(
                    account_id=account_id, kind=kind[:32],
                    summary=summary[:255]))
        except Exception:
            logger.exception("账号 %s 运行事件写入失败", account_id)


__all__ = ["OperationBusy", "RuntimeAlreadyRunning", "RuntimeControlService"]
