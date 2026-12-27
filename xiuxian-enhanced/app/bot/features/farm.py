# -*- coding: utf-8 -*-
from ...parsers import parse_farm
from .base import CheckResult, Feature, FeatureContext, FeatureResult, FeatureState


class FarmFeature(Feature):
    key = "farm"
    label = "灵田收取"

    def check(self, context: FeatureContext) -> CheckResult:
        state, _ = parse_farm(context.daily_text)
        if state == "ready":
            return CheckResult(FeatureState.READY, "日常面板显示可收取")
        if state == "cooldown":
            return CheckResult(FeatureState.COOLDOWN, "等待灵田成熟推送")
        return CheckResult(FeatureState.UNKNOWN, "未识别灵田状态")

    async def execute(self, context: FeatureContext) -> FeatureResult:
        result = self.check(context)
        if result.state == FeatureState.READY:
            if await context.bot._farm_collect():
                return FeatureResult("confirmed", "灵田已收取")
            return FeatureResult("failed", "游戏回执未确认灵田收取")
        return FeatureResult("skipped", result.evidence)
