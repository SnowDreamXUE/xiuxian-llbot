# -*- coding: utf-8 -*-
"""悬赏令：接取、等待结束提醒、结算与重启恢复。"""

import asyncio
import logging
import re
from ..parsers import (
    BountyTask,
    DailyStatus,
    daily_summary,
    parse_assistant_bounty,
    parse_bounty_list,
    parse_daily,
    parse_minutes,
    select_assistant_bounty,
)

# 重启后恢复进行中的悬赏令时，结束通知可能在脚本离线期间丢失；超时后尝试直接结算
BOUNTY_RESUME_TIMEOUT = 60 * 60

logger = logging.getLogger("xiuxian")


class BountyMixin:
    @staticmethod
    def _drain_assistant_queue(queue):
        while not queue.empty():
            queue.get_nowait()

    async def _assistant_bounty_choice(self, tasks: list[BountyTask]):
        """等待本轮辅助建议，失败时返回 None 让调用方走原策略。"""
        if not self.cfg.get("assistant_qq"):
            return None
        timeout = float(self.cfg.get("assistant_wait_timeout", 5.0))
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                return None
            try:
                text, _raw = await asyncio.wait_for(
                    self._assistant_bounty_q.get(), remaining)
            except asyncio.TimeoutError:
                return None
            choice = select_assistant_bounty(
                tasks, parse_assistant_bounty(text),
                str(self.cfg.get("assistant_bounty_strategy") or "修为优先"))
            if choice is not None:
                return choice
            logger.warning("辅助悬赏建议无法匹配当前面板，继续等待")

    async def do_bounties(self, st: DailyStatus):
        if st.bounty_left <= 0:
            return
        state = st.state
        for i in range(st.bounty_left):
            logger.info("—— 悬赏令 第 %d/%d 轮 ——", i + 1, st.bounty_left)
            # 前置：必须非闭关状态
            if state == "闭关中":
                await self.cmd("出关")
                state = "空闲中"
            elif state == "宗门闭关中":
                await self.cmd("宗门出关")
                state = "空闲中"
            self._drain_assistant_queue(self._assistant_bounty_q)
            r = await self.cmd("悬赏令刷新")
            if "次数已用尽" in r:
                logger.info("悬赏令刷新次数已用尽")
                return
            if "宗门闭关室中" in r:
                logger.warning("仍在宗门闭关中，尝试宗门出关后重刷")
                await self.cmd("宗门出关")
                state = "空闲中"
                r = await self.cmd("悬赏令刷新")
            tasks = parse_bounty_list(r)
            if not tasks:
                logger.error("悬赏令列表解析失败，原样记录：%s", r[:150])
                return
            enhanced = await self._assistant_bounty_choice(tasks)
            if enhanced is not None:
                best = enhanced
                logger.info(
                    "辅助策略选择悬赏%d（策略=%s，任务=%s）",
                    best.idx, self.cfg.get("assistant_bounty_strategy", "修为优先"),
                    best.name)
            else:
                # 原有策略：成功率最高优先；相同则基础修为奖励最大
                best = max(tasks, key=lambda t: (t.rate, t.reward))
                logger.info("悬赏任务：[%s]，选择 悬赏%d（成功率 %d%%，奖励 %d 修为）",
                            ", ".join(f"{t.idx}:{t.rate}%/{t.reward}" for t in tasks),
                            best.idx, best.rate, best.reward)
            self._drain_queue(self.bounty_done_q)
            res = await self.cmd(f"悬赏令接取{best.idx}")
            if "悬赏令接取成功" not in res:
                logger.error("悬赏令接取失败，原样记录：%s", res[:150])
                return
            minutes = parse_minutes(res) or 10.0
            logger.info("接取成功，预计 %.1f 分钟，等待结束提醒", minutes)
            try:
                await self.wait_task_completion(
                    self.bounty_done_q, timeout=minutes * 60 + 120)
            except asyncio.TimeoutError:
                logger.warning("超时未收到结束提醒，尝试直接结算")
            await self._settle_bounty()
            state = "空闲中"

    async def _settle_bounty(self):
        """执行悬赏令结算并记录结果。"""
        r = await self.cmd("悬赏令结算")
        if "任务达成" in r or "悬赏令结算成功" in r:
            m = re.search(r"增加修为[：:]?\s*(\d+)", r)
            logger.info("悬赏令结算完成 ✔ 增加修为 %s", m.group(1) if m else "?")
        else:
            logger.error("悬赏令结算异常（可能任务失败），原样记录：%s", r[:150])

    async def _resume_active_bounty(self):
        """重启恢复进行中的悬赏令：等待结束通知后结算，返回结算后的日常回复。"""
        logger.warning("检测到悬赏令进行中，恢复等待结束通知")
        try:
            await self.wait_task_completion(
                self.bounty_done_q, timeout=BOUNTY_RESUME_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning("恢复悬赏令等待超时，尝试直接结算")
        await self._settle_bounty()
        r = await self.read_daily_panel("settlement")
        logger.info("悬赏令结算后复核：%s", daily_summary(parse_daily(r)))
        return r
