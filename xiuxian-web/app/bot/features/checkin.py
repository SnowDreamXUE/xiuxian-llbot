# -*- coding: utf-8 -*-
from .base import CheckResult, Feature, FeatureContext, FeatureResult, FeatureState


class CheckinFeature(Feature):
    key = "checkin"
    label = "修仙签到"

    def check(self, context: FeatureContext) -> CheckResult:
        if "修仙签到" not in context.daily_text:
            return CheckResult(FeatureState.UNKNOWN, "面板未包含签到项")
        status = FeatureState.DONE if context.daily_status.signed else FeatureState.READY
        return CheckResult(status, "日常面板签到项")

    async def execute(self, context: FeatureContext) -> FeatureResult:
        reply = await context.bot.cmd("修仙签到")
        confirmed = "签到成功" in reply or "今日已签" in reply
        return FeatureResult("confirmed" if confirmed else "pending", reply[:160])
