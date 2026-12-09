# -*- coding: utf-8 -*-
from datetime import timedelta

from ...parsers import parse_beichuangong
from .base import CheckResult, Feature, FeatureContext, FeatureResult, FeatureState


class BeichuangongFeature(Feature):
    key = "beichuangong"
    label = "被传功提醒"

    def check(self, context: FeatureContext) -> CheckResult:
        state, cooldown = parse_beichuangong(context.daily_text)
        if not context.bot.cfg.get("master_qq"):
            return CheckResult(FeatureState.NOT_APPLICABLE, "未配置师父 QQ")
        if state == "ready":
            return CheckResult(FeatureState.READY, "日常面板显示可被传功")
        if state == "cooldown":
            return CheckResult(FeatureState.COOLDOWN, "被传功冷却中",
                               cooldown.total_seconds())
        return CheckResult(FeatureState.UNKNOWN, "未识别被传功状态")

    async def execute(self, context: FeatureContext) -> FeatureResult:
        result = self.check(context)
        if result.state == FeatureState.READY:
            if await context.bot._beichuangong_go(force=context.manual):
                return FeatureResult("confirmed", "已收到传功回复")
            return FeatureResult("failed", "游戏回执未确认传功")
        if result.state == FeatureState.COOLDOWN and result.cooldown_seconds is not None:
            if result.cooldown_seconds <= timedelta(hours=4).total_seconds():
                context.bot.schedule_beichuangong(result.cooldown_seconds + 120)
        return FeatureResult("skipped", result.evidence)
