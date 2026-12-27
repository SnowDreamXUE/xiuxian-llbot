# -*- coding: utf-8 -*-
"""Coordinates enabled daily features from a shared daily panel snapshot."""

import logging
from datetime import date, timedelta

from ..parsers import daily_summary
from ..services.config_schema import DAILY_TASKS, daily_task_time
from ..tz import now
from .features import (
    BeichuangongFeature,
    BountyFeature,
    CheckinFeature,
    FeatureContext,
    FeatureResult,
    FeatureState,
    FarmFeature,
    PillFeature,
    RealmFeature,
    SectFeature,
    YoulaiFeature,
)

logger = logging.getLogger("xiuxian")

FEATURES = {
    feature.key: feature for feature in (
        CheckinFeature(), PillFeature(), BountyFeature(), SectFeature(),
        RealmFeature(), YoulaiFeature(), FarmFeature(), BeichuangongFeature(),
    )
}
TASKS_THAT_RESTORE_SECLUSION = {"bounty", "realm", "sect"}
SOURCE_LABELS = {
    "startup": "启动检查",
    "daily": "日常检查",
    "scheduled": "计划日常",
    "nightly": "晚间查漏",
    "command": "群指令补做",
}


class DailyOrchestrator:
    def snapshot(self, bot, online: bool) -> dict:
        context = bot._daily_panel
        if context is None:
            return {"state": "unavailable", "error": bot._daily_panel_error}
        stale = (not online or context.sampled_at.date() != now().date()
                 or bool(bot._daily_panel_error))
        status = context.daily_status
        remaining = {"sect": status.sect_left, "bounty": status.bounty_left,
                     "realm": status.realm_left}
        features = {}
        for key, feature in FEATURES.items():
            checked = feature.check(context)
            enabled = (bot._beichuangong_enabled and bool(bot.cfg.get("master_qq"))
                       if key == "beichuangong" else bot._task_enabled(key))
            cooldown_until = None
            if checked.cooldown_seconds is not None:
                cooldown_until = (
                    context.sampled_at + timedelta(seconds=checked.cooldown_seconds)
                ).isoformat()
            features[key] = {
                "enabled": enabled,
                "state": checked.state.value,
                "evidence": checked.evidence,
                "remaining": remaining.get(key),
                "cooldown_until": cooldown_until,
            }
        return {
            "state": "stale" if stale else "fresh",
            "sampled_at": context.sampled_at.isoformat(),
            "business_date": context.sampled_at.date().isoformat(),
            "source": context.source,
            "character_state": status.state,
            "daily_complete": status.daily_complete,
            "enabled_daily_complete": self.is_complete(context),
            "error": bot._daily_panel_error,
            "features": features,
        }

    def is_complete(self, context: FeatureContext) -> bool:
        return all(
            FEATURES[key].check(context).state in (FeatureState.DONE, FeatureState.NOT_APPLICABLE)
            for key in DAILY_TASKS if context.bot._task_enabled(key)
        )

    async def run(self, bot, source: str, key: str | None = None,
                  scheduled_date: date | None = None,
                  daily_context: FeatureContext | None = None):
        current = now()
        if scheduled_date is not None and scheduled_date != current.date():
            return {"completed": False, "reason": "计划日期已过"}
        if key and (not bot._task_enabled(key)
                    or daily_task_time(bot.cfg, key) > current.strftime("%H:%M")):
            return {"completed": False, "reason": "任务已关闭或尚未到时"}

        if daily_context is None:
            await bot.read_daily_panel(source)
            context = bot._daily_panel
        else:
            context = daily_context
        run_date = scheduled_date or context.sampled_at.date()
        if source in ("daily", "startup", "nightly"):
            await bot.handle_cooldown_tasks(context)
        status = context.daily_status
        resumed = None
        if status.bounty_in_progress:
            resumed = FEATURES["bounty"]
            await bot._resume_active_bounty()
        elif status.realm_in_progress:
            resumed = FEATURES["realm"]
            await bot._resume_active_secret_realm(status)
        context = bot._daily_panel
        if self._long_task_active(context):
            raise RuntimeError("长任务仍待结算")
        if resumed is not None:
            await bot._restore_default_state(resumed.label, context.daily_status)
        elif source == "startup":
            await bot._restore_default_state("启动检查", context.daily_status)

        keys = ()
        if key:
            keys = (key,)
        elif source == "command":
            keys = DAILY_TASKS
        elif source == "nightly":
            keys = sorted(DAILY_TASKS, key=lambda task: daily_task_time(bot.cfg, task))

        results = {}
        for task in keys:
            current = now()
            if current.date() != run_date:
                break
            if not bot._task_enabled(task) or (
                source != "command" and daily_task_time(bot.cfg, task) > current.strftime("%H:%M")
            ):
                continue
            feature = FEATURES[task]
            state = feature.check(context).state
            if state != FeatureState.READY:
                # 定时任务重试时，任务可能已经完成，只剩闭关待恢复。
                if (state == FeatureState.DONE and key in TASKS_THAT_RESTORE_SECLUSION
                        and feature is not resumed):
                    await bot._restore_default_state(feature.label, context.daily_status)
                continue
            outcome = await feature.execute(context)
            if outcome.status == "confirmed":
                # 回执已明确成功（如签到），无需再发「日常」复核。
                results[task] = "confirmed"
                continue
            await bot.read_daily_panel(source)
            context = bot._daily_panel
            if self._long_task_active(context):
                raise RuntimeError(f"{feature.label}仍待结算")
            confirmed = feature.check(context).state == FeatureState.DONE
            results[task] = "confirmed" if confirmed else outcome.status
            if task in TASKS_THAT_RESTORE_SECLUSION:
                await bot._restore_default_state(feature.label, context.daily_status)
            if not confirmed:
                logger.warning("%s执行后日常面板尚未确认完成", feature.label)
                if key:
                    raise RuntimeError(f"{feature.label}尚未确认完成")

        complete = run_date == now().date() and self.is_complete(context)
        if complete and source == "nightly" and now().date() == run_date:
            await bot.client.send_group("今日任务全部完成")
        tag = SOURCE_LABELS.get(source, source)
        if key:
            tag = f"{tag}·{FEATURES[key].label}"
        logger.info("流程复核[%s]：%s", tag, daily_summary(context.daily_status))
        return {"completed": complete, "features": results}

    @staticmethod
    def _long_task_active(context: FeatureContext) -> bool:
        return (context.daily_status.bounty_in_progress
                or context.daily_status.realm_in_progress or context.bot._secret_realm_active)

    async def execute_one(self, bot, key: str, source: str = "api") -> FeatureResult:
        feature = FEATURES.get(key)
        if feature is None:
            return FeatureResult("failed", f"未知功能：{key}")
        async with bot._daily_lock, bot.op_lock:
            daily_text = await bot.read_daily_panel(source)
            status = bot._daily_panel.daily_status
            if status.bounty_in_progress or status.realm_in_progress or bot._secret_realm_active:
                return FeatureResult("skipped", "已有长任务进行中")
            context = self._context(bot, daily_text, status, source, manual=True)
            result = feature.check(context)
            if result.state == FeatureState.DONE:
                return FeatureResult("skipped", "今日已完成")
            if result.state != FeatureState.READY:
                return FeatureResult("skipped", result.evidence or result.state.value)
            outcome = await feature.execute(context)
            if outcome.status == "confirmed":
                # 回执已明确成功，无需再发「日常」复核。
                return outcome
            if key in {"checkin", "pill", "sect", "bounty", "realm"}:
                await bot.read_daily_panel(source)
                refreshed = feature.check(bot._daily_panel)
                if key in TASKS_THAT_RESTORE_SECLUSION:
                    await bot._restore_default_state(feature.label, bot._daily_panel.daily_status)
                if refreshed.state == FeatureState.DONE:
                    return FeatureResult("confirmed", "日常面板已确认完成")
                if outcome.status == "pending":
                    return FeatureResult("failed", "日常面板尚未确认完成")
            return outcome

    @staticmethod
    def _context(bot, daily_text, status, source="daily", manual=False):
        return FeatureContext(
            bot=bot,
            daily_text=daily_text,
            daily_status=status,
            sampled_at=now(),
            source=source,
            manual=manual,
        )


orchestrator = DailyOrchestrator()
