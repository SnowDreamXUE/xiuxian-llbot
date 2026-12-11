# -*- coding: utf-8 -*-
from .base import CheckResult, Feature, FeatureContext, FeatureResult, FeatureState


class RealmFeature(Feature):
    key = "realm"
    label = "探索秘境/秘域"

    def check(self, context: FeatureContext) -> CheckResult:
        status = context.daily_status
        if not context.bot._realm_type():
            return CheckResult(FeatureState.NOT_APPLICABLE, "未选择探索类型")
        if status.realm_in_progress:
            return CheckResult(FeatureState.IN_PROGRESS, "探索进行中")
        if status.realm_done:
            return CheckResult(FeatureState.DONE, "日常面板已完成")
        if status.realm_left > 0:
            return CheckResult(FeatureState.READY, f"剩余次数={status.realm_left}")
        return CheckResult(FeatureState.UNKNOWN, "未识别探索剩余次数")

    async def execute(self, context: FeatureContext) -> FeatureResult:
        await context.bot._explore_by_type(
            context.daily_status,
            context.daily_status.state if context.manual else "",
        )
        return FeatureResult("pending", "探索流程已结束")
