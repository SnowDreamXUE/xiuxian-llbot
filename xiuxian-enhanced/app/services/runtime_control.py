# -*- coding: utf-8 -*-
"""Runtime 控制服务：Web 层操作机器人的唯一入口。"""

import asyncio

from sqlalchemy.orm import sessionmaker

from ..runtime.runtime import BotRuntime, OperationBusy
from .config_schema import ConfigError, FIELD_DEFS, validate_full_config
from .config_service import ConfigService


class RuntimeControlService:
    def __init__(self, engine, session_factory: sessionmaker,
                 config_service: ConfigService):
        self.engine = engine
        self.session_factory = session_factory
        self.config = config_service
        self.runtime: BotRuntime | None = None
        self.operations: dict = {}
        self._startup: asyncio.Task | None = None
        self._stopping = False

    def load_bot_config(self) -> dict:
        with self.session_factory() as db:
            return self.config.load_bot_cfg(db)

    def start_bot(self) -> BotRuntime:
        """创建并启动 BotRuntime（配置来自数据库）。

        必填字段（ws_url/group_id/self_qq）缺失或非法时拒绝启动。
        """
        if self.runtime is not None or self._stopping:
            raise OperationBusy("机器人已在运行")
        cfg = self.load_bot_config()
        missing = [
            f["label"] for f in FIELD_DEFS
            if f.get("required") and cfg.get(f["name"]) in (None, "")
        ]
        if missing:
            raise ConfigError(
                "配置不完整，无法启动机器人，缺少：" + "、".join(missing)
                + "（请在连接配置页填写）")
        validate_full_config({field["name"]: cfg[field["name"]]
                              for field in FIELD_DEFS if field.get("required")})
        runtime = BotRuntime(
            cfg,
            on_event=self._record_event,
        )
        self.runtime = runtime
        self._startup = asyncio.create_task(runtime.start())
        return runtime

    async def start_and_wait(self) -> dict:
        runtime = self.start_bot()
        try:
            await self._startup
            await asyncio.wait_for(
                runtime.bot.client.online.wait(),
                timeout=runtime.cfg.get("api_timeout", 15),
            )
        except TimeoutError:
            return {"completed": False, "message": "连接超时，机器人正在后台重连"}
        return {"completed": True}

    async def stop_bot(self) -> None:
        if self.runtime is None or self._stopping:
            return
        self._stopping = True
        runtime = self.runtime
        try:
            if self._startup and not self._startup.done():
                self._startup.cancel()
                await asyncio.gather(self._startup, return_exceptions=True)
            await runtime.shutdown()
        finally:
            self.runtime = None
            self._stopping = False

    def reload_configuration(self, actor: str, source_ip: str | None) -> dict:
        """从数据库重读配置并应用到运行中的机器人。

        返回应用状态；机器人未运行时仅返回 {applied: False}。
        """
        if self.runtime is None:
            return {"applied": False, "reason": "机器人未运行"}
        with self.session_factory() as db:
            new_cfg = self.config.load_bot_cfg(db)
        old_cfg = self.runtime.cfg
        changed = [k for k, v in new_cfg.items() if old_cfg.get(k) != v
                   and not k.startswith("_")]
        secrets_changed = [k for k in changed
                           if k in ("access_token",)]
        result = self.runtime.apply_config(new_cfg, changed, secrets_changed)
        with self.session_factory() as db:
            self.config.auth.audit(
                db, actor, "config.apply", "bot_settings", "success",
                {"changed": changed}, source_ip)
            db.commit()
        result["applied"] = True
        result["changed"] = changed
        return result

    def _record_event(self, kind: str, summary: str):
        from ..db.engine import record_runtime_event
        record_runtime_event(self.engine, kind, summary)
