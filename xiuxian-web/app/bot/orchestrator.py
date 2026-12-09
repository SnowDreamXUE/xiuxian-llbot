# -*- coding: utf-8 -*-
"""Coordinates enabled daily features from a shared daily panel snapshot."""

import logging
from datetime import timedelta

from ..parsers import daily_summary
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

DAILY_FEATURES = (
    CheckinFeature(), PillFeature(), SectFeature(), BountyFeature(),
)
FEATURES = {
    feature.key: feature for feature in (
        *DAILY_FEATURES, RealmFeature(), YoulaiFeature(), FarmFeature(),
        BeichuangongFeature(),
    )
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
            feature.check(context).state in (FeatureState.DONE, FeatureState.NOT_APPLICABLE)
            for feature in (*DAILY_FEATURES, FEATURES["realm"])
            if context.bot._task_enabled(feature.key)
        )

    async def run(self, bot, source: str):
        await bot.read_daily_panel(source)
        context = bot._daily_panel
        status = context.daily_status
        if status.bounty_in_progress:
            await bot._resume_active_bounty()
        elif status.realm_in_progress:
            await bot._resume_active_secret_realm(status)
        context = bot._daily_panel
        if (context.daily_status.bounty_in_progress
                or context.daily_status.realm_in_progress or bot._secret_realm_active):
            return {"completed": False, "reason": "长任务仍待结算"}

        if source == "nightly" and self.is_complete(context):
            await bot.client.send_group("今日日常任务已全部完成")

        results = {}
        for feature in DAILY_FEATURES:
            if (bot._task_enabled(feature.key)
                    and feature.check(context).state == FeatureState.READY):
                result = await feature.execute(context)
                results[feature.key] = result.status
                if feature.key in {"sect", "bounty"}:
                    await bot.read_daily_panel(source)
                    context = bot._daily_panel

        await bot.handle_cooldown_tasks(context)
        if {"checkin", "pill"}.intersection(results) and not {"sect", "bounty"}.intersection(results):
            await bot.read_daily_panel(source)
            context = bot._daily_panel
        realm = FEATURES["realm"]
        if (bot._task_enabled("realm")
                and realm.check(context).state == FeatureState.READY):
            results["realm"] = (await realm.execute(context)).status
            await bot.read_daily_panel(source)
            context = bot._daily_panel

        complete = self.is_complete(context)
        await bot._restore_default_state_if_complete("每日流程", context.daily_status)
        logger.info("流程复核：%s", daily_summary(context.daily_status))
        return {"completed": complete, "features": results}

    async def execute_one(self, bot, key: str, source: str = "api") -> FeatureResult:
        feature = FEATURES.get(key)
        if feature is None:
            return FeatureResult("failed", f"未知功能：{key}")
        async with bot.op_lock:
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
            if key in {"checkin", "pill", "sect", "bounty", "realm"}:
                await bot.read_daily_panel(source)
                refreshed = feature.check(bot._daily_panel)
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
