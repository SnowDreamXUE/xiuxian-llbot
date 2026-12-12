# -*- coding: utf-8 -*-
"""冷却类任务：灵田收取、游历感悟与被传功。"""

import asyncio
import logging
from datetime import datetime, timedelta

from ..tz import now
from .features import (
    BeichuangongFeature,
    FeatureState,
    FarmFeature,
    YoulaiFeature,
)

logger = logging.getLogger("xiuxian")


class CooldownMixin:
    async def _farm_collect(self):
        """发送「灵田收取」并校验（需已持有 op_lock）"""
        r = await self.cmd("灵田收取")
        if "灵药丰收" in r:
            logger.info("灵田收取 ✔（%s）", r.split("\n")[1][:40] if "\n" in r else r[:60])
            return True
        logger.warning("灵田收取返回：%s", r[:100])
        return False

    async def collect_farm(self):
        async with self.op_lock:
            if self.cfg.get("task_farm_enabled", True):
                await self._farm_collect()

    async def _youlai_go(self):
        """发送「游历感悟」（需已持有 op_lock）"""
        r = await self.cmd("游历感悟")
        if any(word in r for word in ("冷却", "时间未到", "还没到")):
            logger.warning("游历感悟仍在冷却：%s", r[:80])
            return False
        logger.info("游历感悟 ✔：%s", r[:80])
        return True

    def schedule_youlai(self, delay_seconds: float):
        """定时执行游历感悟（冷却低于 4 小时时安排）"""
        self._cancel_cooldown_task("youlai")

        async def _runner():
            try:
                await asyncio.sleep(delay_seconds)
                async with self.op_lock:
                    if self.cfg.get("task_youlai_enabled", True):
                        await self._youlai_go()
            except asyncio.CancelledError:
                raise
            finally:
                if self._cooldown_tasks.get("youlai") is asyncio.current_task():
                    self._cooldown_tasks.pop("youlai", None)
        due = datetime.now() + timedelta(seconds=delay_seconds)
        logger.info("游历感悟：已安排定时执行，到期 %s", due.strftime("%m-%d %H:%M"))
        task = self._spawn(_runner())
        self._cooldown_tasks["youlai"] = task
        return task

    async def _beichuangong_go(self, force: bool = False):
        """@师父请求被传功（需已持有 op_lock）"""
        if not force and not self._beichuangong_enabled:
            logger.info("传功提醒已关闭，跳过被传功")
            return False
        master = self.cfg.get("master_qq")
        if not master:
            logger.warning("检测到被传功但未配置 master_qq，跳过")
            return False
        self._cancel_cooldown_task("beichuangong")
        await self.client.send_group(f"[CQ:at,qq={int(master)}]")
        logger.info("已在群内提醒师父传功")
        return True

    def schedule_beichuangong(self, due: datetime):
        """以面板采样时间为基准安排一次传功提醒。"""
        self._cancel_cooldown_task("beichuangong")

        async def _runner():
            try:
                await asyncio.sleep(max(0, (due - now()).total_seconds()))
                await self.client.online.wait()
                async with self.op_lock:
                    if self._cooldown_tasks.get("beichuangong") is asyncio.current_task():
                        self._cooldown_tasks.pop("beichuangong")
                        await self._beichuangong_go()
            except Exception:
                logger.exception("定时传功提醒失败")
            finally:
                if (self._cooldown_tasks.get("beichuangong")
                        is asyncio.current_task()):
                    self._cooldown_tasks.pop("beichuangong", None)
        logger.info("被传功：已安排定时执行，到期 %s", due.strftime("%m-%d %H:%M"))
        task = self._spawn(_runner())
        self._cooldown_tasks["beichuangong"] = task
        return task

    async def refresh_beichuangong(self):
        """开启传功提醒后立即根据当前面板更新倒计时。"""
        try:
            await self.client.online.wait()
            async with self.op_lock:
                if self._beichuangong_enabled:
                    await self.read_daily_panel("beichuangong")
                    await BeichuangongFeature().execute(self._daily_panel)
        except Exception:
            logger.exception("检查传功冷却失败")

    def set_beichuangong_enabled(self, enabled: bool) -> str:
        """运行时开关被传功提醒；返回给管理员的状态描述。"""
        if enabled and not self.cfg.get("master_qq"):
            logger.warning("开启传功提醒失败：未配置 master_qq")
            return "开启失败：未配置 master_qq"
        changed = self._beichuangong_enabled != enabled
        self._beichuangong_enabled = enabled
        if not enabled:
            self._cancel_cooldown_task("beichuangong")
        elif changed:
            self._spawn(self.refresh_beichuangong())
        state = "已开启" if enabled else "已关闭"
        suffix = "" if changed else "（当前已是该状态）"
        logger.info("传功提醒%s", state)
        return f"{state}{suffix}"

    async def handle_cooldown_tasks(self, context):
        """按已读取的面板处理冷却类功能，调用方持有操作锁。"""
        for feature in (BeichuangongFeature(), YoulaiFeature(), FarmFeature()):
            enabled = (self._beichuangong_enabled if feature.key == "beichuangong"
                       else self._task_enabled(feature.key))
            if feature.key != "beichuangong":
                self._cancel_cooldown_task(feature.key)
            if enabled and feature.check(context).state in (
                    FeatureState.READY, FeatureState.COOLDOWN):
                await feature.execute(context)
