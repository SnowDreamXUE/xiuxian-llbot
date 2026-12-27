# -*- coding: utf-8 -*-
from datetime import timedelta

from ...parsers import parse_youlai
from .base import CheckResult, Feature, FeatureContext, FeatureResult, FeatureState


class YoulaiFeature(Feature):
    key = "youlai"
    label = "游历感悟"

    def check(self, context: FeatureContext) -> CheckResult:
        state, cooldown = parse_youlai(context.daily_text)
        if state == "ready":
            return CheckResult(FeatureState.READY, "日常面板游历项")
        if state == "cooldown":
            return CheckResult(FeatureState.COOLDOWN, "冷却中",
                               cooldown.total_seconds())
        return CheckResult(FeatureState.UNKNOWN, "未识别游历状态")

    async def execute(self, context: FeatureContext) -> FeatureResult:
        result = self.check(context)
        if result.state == FeatureState.READY:
            if await context.bot._youlai_go():
                return FeatureResult("confirmed", "游历已执行")
            return FeatureResult("failed", "游戏回执显示仍在冷却")
        if result.state == FeatureState.COOLDOWN and result.cooldown_seconds is not None:
            if result.cooldown_seconds <= timedelta(hours=4).total_seconds():
                context.bot.schedule_youlai(result.cooldown_seconds + 120)
        return FeatureResult("skipped", result.evidence)
