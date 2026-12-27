# -*- coding: utf-8 -*-
from .base import CheckResult, Feature, FeatureContext, FeatureResult, FeatureState


class BountyFeature(Feature):
    key = "bounty"
    label = "悬赏令"

    def check(self, context: FeatureContext) -> CheckResult:
        if "悬赏令" not in context.daily_text:
            return CheckResult(FeatureState.UNKNOWN, "面板未包含悬赏令")
        status = context.daily_status
        if status.bounty_in_progress:
            state = FeatureState.IN_PROGRESS
        elif status.bounty_left < 0:
            state = FeatureState.UNKNOWN
        elif status.bounty_left == 0:
            state = FeatureState.DONE
        else:
            state = FeatureState.READY
        return CheckResult(state, f"剩余次数={status.bounty_left}")

    async def execute(self, context: FeatureContext) -> FeatureResult:
        await context.bot.do_bounties(context.daily_status)
        return FeatureResult("pending", "悬赏已执行，等待结算复核")
