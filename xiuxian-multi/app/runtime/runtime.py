# -*- coding: utf-8 -*-
"""BotRuntime：单实例机器人生命周期、调度器、状态快照与受控操作。

Web 层只能通过本类的显式方法操作机器人，不能直接触碰内部字段。
"""

import asyncio
import contextlib
import logging
import time
from collections import deque
from datetime import timedelta
from functools import partial

from .. import __version__

from ..bot import XiuxianBot
from ..log_setup import account_log_context, current_account_id
from ..bot.orchestrator import FEATURES, orchestrator
from ..services.config_schema import DAILY_TASKS, DAILY_TIME_FIELDS, daily_task_time
from ..tz import naive_now

logger = logging.getLogger("xiuxian")

# 定时任务异常重试策略（与旧版一致：最多 3 次，间隔 5 分钟）
RETRY_ATTEMPTS = 3
RETRY_INTERVAL = 300

# 热加载安全的字段（列表/开关/数值）；连接类字段变更需要受控重连
HOT_RELOAD_FIELDS = (
    *DAILY_TIME_FIELDS,
    "default_state", "realm_type", "master_qq", "daily_hour",
    "task_checkin_enabled", "task_pill_enabled", "task_sect_enabled",
    "sect_task_mode",
    "task_bounty_enabled", "task_realm_enabled", "task_youlai_enabled",
    "task_farm_enabled", "task_beichuangong_enabled",
    "dual_cultivation", "dual_time", "send_interval", "api_timeout",
    "reply_timeout", "captcha_ai_enabled", "captcha_click_action",
    "reconnect_initial_seconds", "reconnect_max_seconds",
    "market_monitor", "admin_qq", "bot_qq", "captcha_notify_mode",
    "auto_gift_enabled",
)
CONNECTION_FIELDS = ("ws_url", "access_token", "group_id", "self_qq")


class OperationBusy(RuntimeError):
    """同名受控任务已在执行。"""


class _RecentErrorsHandler(logging.Handler):
    def __init__(self, account_id: int, capacity: int = 30):
        super().__init__(level=logging.ERROR)
        self.account_id = account_id
        self.records: deque = deque(maxlen=capacity)

    def emit(self, record):
        if current_account_id() != self.account_id:
            return
        try:
            self.records.append({
                "time": time.strftime("%m-%d %H:%M:%S",
                                      time.localtime(record.created)),
                "message": self._redact(record.getMessage())[:300],
            })
        except Exception:
            pass

    def _redact(self, message: str) -> str:
        return self.manager.redact(self.account_id, message) \
            if hasattr(self, "manager") else message


class BotRuntime:
    def __init__(self, account_id: int, cfg: dict, logs, on_event=None):
        self.account_id = account_id
        self.cfg = cfg
        self.logs = logs
        self.errors = _RecentErrorsHandler(account_id)
        self.errors.manager = logs
        self.logs.set_account_debug(account_id, bool(cfg.get("debug", False)))
        self.logs.register_secrets(account_id, [
            cfg.get("access_token"),
            *(provider.get("api_key")
              for provider in cfg.get("captcha_ai_providers", [])),
        ])
        self.logs.account_logger(account_id, str(cfg["self_qq"]),
                                 str(cfg.get("bot_name") or account_id),
                                 bool(cfg.get("debug", False)))
        with account_log_context(self.account_id, cfg["self_qq"],
                                 cfg.get("bot_name") or account_id):
            self.bot = XiuxianBot(cfg)
        self.on_event = on_event or (lambda kind, summary: None)
        self._ws_task: asyncio.Task | None = None
        self._scheduler_task: asyncio.Task | None = None
        self._scheduled_worker: asyncio.Task | None = None
        self._post_connect_task: asyncio.Task | None = None
        self._scheduler_wake = asyncio.Event()
        self._scheduled = asyncio.PriorityQueue()
        self._scheduled_pending = {}
        self._scheduled_started = set()
        self._ops: dict[str, asyncio.Task] = {}
        self._stopped = False
        logging.getLogger("xiuxian").addHandler(self.errors)
        self._restart_task: asyncio.Task | None = None

    # ---------- 生命周期 ----------

    async def start(self):
        """Start connection workers and account-scoped schedule tasks."""
        with account_log_context(self.account_id, self.cfg["self_qq"],
                                 self.cfg.get("bot_name") or self.account_id):
            await self._start()

    async def _start(self):
        self._stopped = False
        self._ws_task = asyncio.create_task(self.bot.client.run())
        logger.info(
            "修仙多账号版本 %s 启动（群 %s，挂机号 %s）",
            __version__, self.cfg["group_id"], self.cfg["self_qq"],
        )
        self.on_event("lifecycle", "机器人连接启动")
        self._post_connect_task = asyncio.create_task(self._post_connect_flow())
        self._scheduler_task = asyncio.create_task(self._scheduler_loop())
        self._scheduled_worker = asyncio.create_task(self._run_scheduled())

    async def _post_connect_flow(self):
        """Start account work only after the client verified its login QQ."""
        try:
            await self.bot.client.online.wait()
            login = self.bot.client.login_info or {}
            self.cfg["self_name"] = login.get("nickname") or ""
            logger.info("已验证 LLBot 登录号：%s", login.get("user_id"))
            self.on_event("connect", "已连接并获取登录信息")
            logger.info("等待 5 秒让连接稳定后开始挂机流程")
            await asyncio.sleep(5)
            self.bot._spawn(self.bot.custom_commands_loop())
            try:
                await self.run_with_retries(
                    partial(self.bot.run_daily, "startup"), "启动日常检查")
            except Exception:
                logger.exception("启动日常执行失败")
            if self.cfg.get("market_monitor", True):
                await self.bot.set_market_monitor(True)
            else:
                logger.info("坊市监控未开启（配置 market_monitor=false）")
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("启动流程异常")

    async def shutdown(self):
        """停止接收新工作、取消并等待后台任务、关闭连接。"""
        with account_log_context(self.account_id, self.cfg["self_qq"],
                                 self.cfg.get("bot_name") or self.account_id):
            await self._shutdown()

    async def _shutdown(self):
        self._stopped = True
        self.bot.client.stop()
        for task in self._ops.values():
            task.cancel()
        for task in list(self.bot._bg_tasks):
            task.cancel()
        lifecycle_tasks = [
            task for task in (self._scheduler_task, self._scheduled_worker,
                              self._post_connect_task, self._restart_task)
            if task is not None
        ]
        for task in lifecycle_tasks:
            task.cancel()
        await asyncio.gather(*lifecycle_tasks, return_exceptions=True)
        if self.bot._bg_tasks:
            await asyncio.gather(*self.bot._bg_tasks, return_exceptions=True)
        for name, task in list(self._ops.items()):
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._ops.clear()
        if self._ws_task and not self._ws_task.done():
            self._ws_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._ws_task
        self.on_event("lifecycle", "机器人已停止")
        logging.getLogger("xiuxian").removeHandler(self.errors)
        self.logs.close_account(self.account_id)

    @staticmethod
    async def run_with_retries(fn, description: str,
                               attempts: int = RETRY_ATTEMPTS):
        """执行可恢复的定时流程，失败后按固定间隔重试（旧版策略）。"""
        for attempt in range(1, attempts + 1):
            try:
                return await fn()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("%s异常（第 %d 次尝试）", description, attempt)
                if attempt < attempts:
                    await asyncio.sleep(RETRY_INTERVAL)
                else:
                    raise

    # ---------- 调度器（Asia/Shanghai） ----------

    def _schedule_entries(self, date):
        yield f'{self.cfg.get("daily_hour", 8):02d}:00', "日常检查", self.bot.run_daily
        for key in DAILY_TASKS:
            yield (daily_task_time(self.cfg, key), f"计划日常:{key}",
                   partial(self.bot.run_daily, "scheduled", key=key, scheduled_date=date))
        yield "22:00", "晚间查漏", self.bot.nightly_check
        yield self.cfg["dual_time"], "双修", self.bot.run_dual_cultivation

    async def _scheduler_loop(self):
        previous = naive_now()
        previous_targets = {}
        # 补入本次启动时今日已到点的任务，具体功能会自行跳过已完成项。
        first_iteration = True
        while not self._stopped:
            current = naive_now()
            midnight = current.replace(hour=0, minute=0, second=0, microsecond=0)
            if current.date() != previous.date():
                self._scheduled_started.clear()
                self._scheduled_pending.clear()
            next_target = midnight + timedelta(days=1)
            due_daily_tasks = []
            for priority, (start, name, handler) in enumerate(self._schedule_entries(current.date())):
                hour, minute = map(int, start.split(":"))
                target = midnight.replace(hour=hour, minute=minute)
                changed = previous_targets.get(name, start) != start
                previous_targets[name] = start
                if changed:
                    self._scheduled_pending.pop(name, None)
                if name in self._scheduled_started or name in self._scheduled_pending:
                    continue
                is_due = target <= current and (
                    first_iteration or previous < target or changed)
                if first_iteration and name.startswith("计划日常:") and is_due:
                    due_daily_tasks.append((target, priority, name))
                    continue
                if first_iteration and name == "日常检查" and is_due:
                    # 连接后的启动检查已经完成日常面板校验。
                    self._scheduled_started.add(name)
                    continue
                if first_iteration and name == "双修" and is_due:
                    # 重启补跑：复用启动日常检查的面板，次数耗尽则跳过。
                    handler = self._run_startup_dual
                if is_due:
                    self._scheduled_pending[name] = (target, handler)
                    self._scheduled.put_nowait((target, priority, name))
                elif target > current:
                    next_target = min(next_target, target)
            if due_daily_tasks:
                due_daily_tasks.sort()
                keys = tuple(name.partition(":")[2]
                             for _, _, name in due_daily_tasks)
                target = due_daily_tasks[0][0]
                priority = due_daily_tasks[0][1]
                name = "计划日常:启动补跑"
                handler = partial(
                    self._run_scheduled_daily_batch, target.date(), keys)
                self._scheduled_pending[name] = (target, handler)
                self._scheduled.put_nowait((target, priority, name))
            previous = current
            self._scheduler_wake.clear()
            try:
                await asyncio.wait_for(
                    self._scheduler_wake.wait(),
                    timeout=max(0.05, (next_target - naive_now()).total_seconds()),
                )
            except TimeoutError:
                pass
            first_iteration = False

    async def _run_scheduled_daily_batch(self, scheduled_date, keys):
        """共用面板状态补跑启动时已到时的日常项。"""
        daily_context = None
        reuse_daily_context = True
        for key in keys:
            if scheduled_date != naive_now().date():
                return

            async def run_task():
                nonlocal daily_context, reuse_daily_context
                try:
                    result = await self.bot.run_daily(
                        "scheduled", key=key, scheduled_date=scheduled_date,
                        daily_context=daily_context,
                        reuse_daily_context=reuse_daily_context)
                    daily_context = self.bot._daily_panel
                    reuse_daily_context = True
                    return result
                except asyncio.CancelledError:
                    raise
                except Exception:
                    daily_context = None
                    reuse_daily_context = False
                    raise

            try:
                await self.run_with_retries(run_task, f"计划日常:{key}")
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("计划日常:%s 重试耗尽", key)

    async def _run_startup_dual(self):
        """重启补跑双修：复用启动日常检查的面板，不额外发送「日常」。

        双修与羁绊双修剩余次数均为 0 时跳过；面板不可用或未识别时按原逻辑执行。
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 120  # 等待启动日常检查产出面板
        while True:
            context = self.bot._daily_panel
            if (context is not None and not self.bot._daily_panel_error
                    and context.sampled_at.date() == naive_now().date()):
                break
            if loop.time() >= deadline:
                context = None
                break
            await asyncio.sleep(2)
        async with self.bot.op_lock:
            context = self.bot._daily_panel  # 启动检查结束后复核一次
            if (context is not None and not self.bot._daily_panel_error
                    and context.sampled_at.date() == naive_now().date()):
                status = context.daily_status
                if status.dual_left == 0 and status.bond_dual_left == 0:
                    logger.info("双修与羁绊双修次数均已用尽，跳过重启补跑双修")
                    return
                logger.info("启动面板：双修剩=%s 羁绊双修剩=%s，执行双修",
                            status.dual_left, status.bond_dual_left)
            else:
                logger.warning("启动日常面板不可用，按原逻辑执行重启补跑双修")
            await self.bot.run_dual_cultivation()

    async def _run_scheduled(self):
        while True:
            target, priority, name = await self._scheduled.get()
            if not self.bot.client.online.is_set():
                await self.bot.client.online.wait()
                self._scheduled.put_nowait((target, priority, name))
                continue
            pending = self._scheduled_pending.get(name)
            if pending is None or pending[0] != target or target.date() != naive_now().date():
                continue
            if active := self._active_operation(name):
                # 等待期间保留队列排序，配置更新可插入更早到时的任务。
                await asyncio.wait({active})
                self._scheduled.put_nowait((target, priority, name))
                continue
            try:
                handler = pending[1]
                task = self._run_op(name, lambda: self.run_with_retries(
                    partial(self._run_for_date, target.date(), handler), name))
                self._scheduled_pending.pop(name)
                self._scheduled_started.add(name)
                await asyncio.wait({task})
                if not task.cancelled():
                    task.result()
            except OperationBusy:
                await asyncio.sleep(0.1)
                self._scheduled.put_nowait((target, priority, name))
            except Exception:
                logger.exception("计划项 %s 重试耗尽", name)

    @staticmethod
    async def _run_for_date(date, handler):
        if date == naive_now().date():
            return await handler()

    # ---------- 配置热更新 ----------

    def apply_config(self, new_cfg: dict, changed: list[str],
                     secrets_changed: list[str]) -> dict:
        """应用新配置：安全字段热加载；连接字段变更时受控重连。"""
        with account_log_context(self.account_id, self.cfg["self_qq"],
                                 self.cfg.get("bot_name") or self.account_id):
            return self._apply_config(new_cfg, changed, secrets_changed)

    def _apply_config(self, new_cfg: dict, changed: list[str],
                      secrets_changed: list[str]) -> dict:
        connection_changed = [f for f in changed + secrets_changed
                              if f in CONNECTION_FIELDS]
        self.cfg.update({k: v for k, v in new_cfg.items()})
        self.logs.register_secrets(self.account_id, [
            self.cfg.get("access_token"),
            *(provider.get("api_key")
              for provider in self.cfg.get("captcha_ai_providers", [])),
        ])
        self.bot.update_injected_config(new_cfg)
        if {"master_qq", "task_beichuangong_enabled"}.intersection(changed):
            self.bot.set_beichuangong_enabled(bool(
                self.cfg.get("master_qq") and self.cfg.get("task_beichuangong_enabled", True)))
        if ({"daily_hour", "dual_time"} | DAILY_TIME_FIELDS).intersection(changed):
            self._scheduler_wake.set()
        if "task_youlai_enabled" in changed and not new_cfg.get(
                "task_youlai_enabled", True):
            self.bot._cancel_cooldown_task("youlai")
        self.bot._captcha_ai = type(self.bot._captcha_ai)(self.cfg)
        if "debug" in changed:
            self.logs.set_account_debug(
                self.account_id, bool(self.cfg.get("debug")))
        result = {"hot_applied": [f for f in changed
                                  if f in HOT_RELOAD_FIELDS],
                  "connection_restart": connection_changed,
                  "secrets_changed": secrets_changed}
        if connection_changed and not self._stopped:
            logger.warning("连接配置变更（%s），执行受控重连",
                           "、".join(connection_changed))
            self.on_event("config", "连接配置变更，受控重连")
            self.bot._daily_panel = None
            if self._restart_task is None or self._restart_task.done():
                self.bot.client.online.clear()
                for task in (*self._ops.values(), *self.bot._bg_tasks):
                    task.cancel()
                self._restart_task = asyncio.create_task(self._restart_ws())
        else:
            self.on_event(
                "config", "配置已应用：%s" % ("、".join(changed) or "无字段变更"))
        return result

    async def _restart_ws(self):
        """受控重连：取消旧连接任务并重新启动。"""
        old = self._ws_task
        self.bot.client.stop()
        self.bot.client.online.clear()
        tasks = {*self._ops.values(), *self.bot._bg_tasks}
        if self._post_connect_task is not None:
            tasks.add(self._post_connect_task)
        if old is not None:
            tasks.add(old)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.bot._cooldown_tasks.clear()
        self.bot._clear_captcha_state()
        # Any queued work was selected against the previous character or group.
        self._scheduled_pending.clear()
        while not self._scheduled.empty():
            self._scheduled.get_nowait()
        self.bot._daily_panel = None
        self.bot._daily_panel_error = None
        self.bot._drain_queue(self.bot.reply_q)
        self.bot._drain_queue(self.bot.bounty_done_q)
        self.bot._drain_queue(self.bot.realm_done_q)
        self.bot.client._stopped = False
        self.bot.client.online.clear()
        self.bot.client.ws = None
        self._ws_task = asyncio.create_task(self.bot.client.run())
        self._post_connect_task = asyncio.create_task(self._post_connect_flow())
        self.on_event("connect", "WebSocket 受控重连已启动")

    # ---------- 受控操作 ----------

    def _run_op(self, name: str, coro_factory):
        """启动命名受控任务；同名任务执行中时拒绝（防重复并发）。"""
        if self._stopped or (self._restart_task and not self._restart_task.done()):
            raise OperationBusy("机器人正在切换连接，请稍后重试")
        task = self._active_operation(name)
        if task is not None and not task.done():
            raise OperationBusy(f"「{name}」正在执行中，请等待完成")
        with account_log_context(self.account_id, self.cfg["self_qq"],
                                 self.cfg.get("bot_name") or self.account_id):
            self._ops[name] = asyncio.create_task(coro_factory())
        self.on_event("operation", f"手动操作：{name}")
        return self._ops[name]

    def _active_operation(self, name: str):
        def is_daily(task_name):
            return (task_name in {"日常检查", "晚间查漏"}
                    or task_name.startswith(("单项功能:", "计划日常:")))

        for running_name, task in self._ops.items():
            if (not task.done()
                    and (running_name == name or (is_daily(name) and is_daily(running_name)))):
                return task
        return None

    def op_state(self, name: str) -> str:
        task = self._ops.get(name)
        if task is None:
            return "idle"
        if task.cancelled():
            return "cancelled"
        return "running" if not task.done() else (
            "success" if task.exception() is None else "failed")

    def op_result(self, name: str):
        task = self._ops.get(name)
        if task is None or not task.done() or task.cancelled():
            return None
        return task.exception()

    def start_daily(self):
        return self._run_op("日常检查", lambda: self.run_with_retries(
            self.bot.run_daily, "手动日常检查"))

    def nightly_check(self):
        return self._run_op("晚间查漏", lambda: self.run_with_retries(
            self.bot.nightly_check, "手动晚间查漏"))

    def explore_secret_realm(self):
        return self.start_feature("realm")

    def start_herb_listing(self):
        if self.bot._herb_listing_active:
            raise OperationBusy("药材上架正在执行中")
        task = self._run_op("药材上架", self.bot.run_herb_listing)
        self.bot._herb_listing_active = True
        task.add_done_callback(lambda _: setattr(self.bot, "_herb_listing_active", False))
        return task

    def start_feature(self, key: str):
        if key not in FEATURES:
            raise ValueError(f"未知功能：{key}")
        return self._run_op(
            f"单项功能:{key}",
            lambda: orchestrator.execute_one(self.bot, key, source="web"))

    async def set_market_monitor(self, enabled: bool):
        with account_log_context(self.account_id, self.cfg["self_qq"],
                                 self.cfg.get("bot_name") or self.account_id):
            await self.bot.set_market_monitor(enabled)
            return {"enabled": enabled}

    async def set_dual_cultivation(self, enabled: bool) -> str:
        with account_log_context(self.account_id, self.cfg["self_qq"],
                                 self.cfg.get("bot_name") or self.account_id):
            result = self.bot.set_dual_cultivation_enabled(enabled)
            self.on_event("operation", f"双修开关：{result}")
            return result

    async def set_beichuangong(self, enabled: bool) -> str:
        with account_log_context(self.account_id, self.cfg["self_qq"],
                                 self.cfg.get("bot_name") or self.account_id):
            result = self.bot.set_beichuangong_enabled(enabled)
            self.on_event("operation", f"传功提醒开关：{result}")
            return result

    # ---------- 状态快照 ----------

    def get_status(self) -> dict:
        client = self.bot.client
        online = client.online.is_set() and not self._stopped
        switches = {
            "market_monitor": bool(self.bot._market_monitor_task
                                   and not self.bot._market_monitor_task.done()),
            "dual_cultivation": self.bot._dual_cultivation_enabled,
            "beichuangong": self.bot._beichuangong_enabled and bool(self.cfg.get("master_qq")),
        }
        return {
            "account_id": self.account_id,
            "online": online,
            "transport_connected": client.connected.is_set(),
            "connection_error": client.last_error,
            "stopped": self._stopped,
            "ws_url": self.cfg.get("ws_url", ""),
            "group_id": self.cfg.get("group_id"),
            "self_qq": self.cfg.get("self_qq"),
            "self_name": self.cfg.get("self_name") or "",
            "captcha_pending": not self.bot._captcha_cleared.is_set(),
            "captcha_ai_enabled": bool(self.cfg.get("captcha_ai_enabled")),
            "captcha_provider_mode": self.cfg.get("captcha_provider_mode"),
            "captcha_provider_available": bool(
                self.cfg.get("captcha_ai_providers")),
            "captcha": {
                "started_at": (self.bot._captcha_started_at.isoformat()
                               if self.bot._captcha_started_at else None),
                "expires_at": (self.bot._captcha_expires_at.isoformat()
                               if self.bot._captcha_expires_at else None),
                "last_reason": self.bot._captcha_last_reason,
            },
            "secret_realm_active": self.bot._secret_realm_active,
            "herb_listing_active": self.bot._herb_listing_active,
            "runtime_switches": switches,
            "daily_panel": orchestrator.snapshot(self.bot, online),
            "feature_switches": {
                name: bool(self.cfg.get(name, True))
                for name in (
                    "task_checkin_enabled", "task_pill_enabled",
                    "task_sect_enabled", "task_bounty_enabled",
                    "task_realm_enabled", "task_youlai_enabled",
                    "task_farm_enabled", "task_beichuangong_enabled",
                )
            },
            "operations": {name: self.op_state(name) for name in self._ops},
            "recent_errors": list(self.errors.records)[-10:],
            "bg_task_count": len(self.bot._bg_tasks),
        }
