# -*- coding: utf-8 -*-
"""主流程：每日流程与晚间查漏。"""

from ..parsers import DailyStatus, parse_daily
from ..tz import now
from .features import FeatureContext
from .orchestrator import orchestrator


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
            text = await self.cmd("日常")
            status = parse_daily(text)
            if status.state == "未知":
                raise ValueError("未识别日常面板角色状态")
        except (ValueError, TimeoutError, ConnectionError) as error:
            self._daily_panel_error = str(error)
            raise
        self._daily_panel_error = None
        self._daily_panel = FeatureContext(self, text, status, now(), source)
        return text

    async def run_daily(self, source: str = "daily"):
        async with self.op_lock:
            return await orchestrator.run(self, source)
