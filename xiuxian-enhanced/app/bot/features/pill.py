# -*- coding: utf-8 -*-
import asyncio

from .base import CheckResult, Feature, FeatureContext, FeatureResult, FeatureState

# 领取可能触发验证码，验证通过后丹药才到账（实测约 12 秒）；
# 宽限等待避免紧随其后的日常复核抢在到账前执行。
PILL_GRACE_SECONDS = 12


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
        # 宽限期间若弹出验证码，由 base.cmd 的验证码门控在后续复核时自动暂停等待。
        await asyncio.sleep(PILL_GRACE_SECONDS)
        return FeatureResult("pending", "已发送，等待日常面板复核")
