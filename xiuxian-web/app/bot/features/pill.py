# -*- coding: utf-8 -*-
from .base import CheckResult, Feature, FeatureContext, FeatureResult, FeatureState


class PillFeature(Feature):
    key = "pill"
    label = "宗门丹药领取"

    def check(self, context: FeatureContext) -> CheckResult:
        if "宗门丹药领取" not in context.daily_text:
            return CheckResult(FeatureState.UNKNOWN, "面板未包含丹药项")
        state = FeatureState.DONE if context.daily_status.pill_done else FeatureState.READY
        return CheckResult(state, "日常面板丹药项")

    async def execute(self, context: FeatureContext) -> FeatureResult:
        # This reply is not consistently directed to the active account.
        await context.bot.client.send_group("宗门丹药领取")
        return FeatureResult("pending", "已发送，等待日常面板复核")
