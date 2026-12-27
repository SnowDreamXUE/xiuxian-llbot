# -*- coding: utf-8 -*-
from .base import CheckResult, Feature, FeatureContext, FeatureResult, FeatureState


class SectFeature(Feature):
    key = "sect"
    label = "宗门任务"

    def check(self, context: FeatureContext) -> CheckResult:
        if "宗门任务" not in context.daily_text:
            return CheckResult(FeatureState.UNKNOWN, "面板未包含宗门任务")
        remaining = context.daily_status.sect_left
        if remaining < 0:
            state = FeatureState.UNKNOWN
        elif remaining == 0:
            state = FeatureState.DONE
        else:
            state = FeatureState.READY
        return CheckResult(state, f"剩余次数={remaining}")

    async def execute(self, context: FeatureContext) -> FeatureResult:
        await context.bot.do_sect_tasks(context.daily_status)
        return FeatureResult("pending", "宗门任务已执行，等待流程复核")
