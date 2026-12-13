# -*- coding: utf-8 -*-
"""日常状态检查、定时执行与补做。"""

import asyncio
import logging
from datetime import date

from ..parsers import DailyStatus, parse_daily
from ..tz import now
from .features import FeatureContext
from .orchestrator import orchestrator

logger = logging.getLogger("xiuxian")


class DailyMixin:
    def _task_enabled(self, name: str) -> bool:
        return bool(self.cfg.get(f"task_{name}_enabled", True))

    async def nightly_check(self):
        return await self.run_daily("nightly")

    async def daily(self) -> DailyStatus:
        """查询一次日常状态。"""
        return parse_daily(await self.read_daily_panel("status"))

    async def read_daily_panel(self, source: str) -> str:
        try:
            text = await self.cmd("日常", keywords=("当前状态",))
            status = parse_daily(text)
            if status.state == "未知":
                raise ValueError("未识别日常面板角色状态")
        except (ValueError, TimeoutError, ConnectionError) as error:
            self._daily_panel_error = str(error)
            raise
        self._daily_panel_error = None
        self._daily_panel = FeatureContext(self, text, status, now(), source)
        return text

    async def run_daily(self, source: str = "daily", *, key: str | None = None,
                        scheduled_date: date | None = None,
                        daily_context: FeatureContext | None = None,
                        reuse_daily_context: bool = False):
        async with self._daily_lock:
            takeover = self._domain_takeover_task
            if takeover is not None and not takeover.done():
                await asyncio.wait({takeover})
            async with self.op_lock:
                if reuse_daily_context:
                    current = now()
                    daily_context = self._daily_panel or daily_context
                    if (daily_context is not None
                            and (self._daily_panel_error
                                 or daily_context.sampled_at.date() != current.date()
                                 or (current - daily_context.sampled_at)
                                 .total_seconds() > 60)):
                        daily_context = None
                else:
                    daily_context = None
                return await orchestrator.run(
                    self, source, key, scheduled_date, daily_context)

    async def _run_daily_command(self, user_id):
        try:
            await self._send_group_notice(f"[CQ:at,qq={user_id}] 已安排补做日常", "日常通知")
            result = await self.run_daily("command")
            message = "今日任务全部完成" if result["completed"] else "日常补做结束，仍有未完成任务"
        except Exception:
            logger.exception("群指令补做日常失败")
            message = "日常补做失败，请查看运行日志"
        await self._send_group_notice(f"[CQ:at,qq={user_id}] {message}", "日常通知")
