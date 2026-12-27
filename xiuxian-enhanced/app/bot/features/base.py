# -*- coding: utf-8 -*-
"""Common feature context and explicit check/execute outcomes."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from ...parsers import DailyStatus


class FeatureState(StrEnum):
    DONE = "done"
    READY = "ready"
    COOLDOWN = "cooldown"
    IN_PROGRESS = "in_progress"
    NOT_APPLICABLE = "not_applicable"
    UNKNOWN = "unknown"


@dataclass
class CheckResult:
    state: FeatureState
    evidence: str = ""
    cooldown_seconds: float | None = None


@dataclass
class FeatureResult:
    status: str
    message: str = ""


@dataclass
class FeatureContext:
    bot: Any
    daily_text: str
    daily_status: DailyStatus
    sampled_at: datetime
    source: str = "daily"
    manual: bool = False


class Feature:
    key = ""
    label = ""

    def check(self, context: FeatureContext) -> CheckResult:
        raise NotImplementedError

    async def execute(self, context: FeatureContext) -> FeatureResult:
        raise NotImplementedError
