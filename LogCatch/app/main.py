# -*- coding: utf-8 -*-
"""Application startup and event routing."""

import asyncio
from datetime import datetime
import logging
import sys

from .config import load_config
from .llbot import LLBotClient
from .parsers import (
    decode_event,
    event_user_id,
    extract_captcha,
    is_group_event,
    is_private_event,
)
from .storage import CaptchaSampleStore, EventStore


logger = logging.getLogger("logcatch")


class LogCatch:
    """Route target group and private events to raw and captcha sample stores."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.event_store = EventStore(cfg)
        self.captcha_store = CaptchaSampleStore(cfg)
        self.client = LLBotClient(cfg, self._on_frame)

    async def _on_frame(self, raw):
        event = decode_event(raw)
        if event is None:
            return

        is_group = is_group_event(event, self.cfg["group_id"])
        is_private = (
            not is_group
            and self.cfg["private_capture_enabled"]
            and is_private_event(event)
        )
        if not is_group and not is_private:
            return

        captured_at = datetime.now().astimezone()
        if is_group:
            self.event_store.save_group_event(event, captured_at)
        else:
            user_id = event_user_id(event)
            if user_id is None:
                logger.warning(
                    "私聊事件缺少 user_id，已忽略：message_id=%s",
                    event.get("message_id", "-"),
                )
                return
            self.event_store.save_private_event(event, captured_at, user_id)

        if not self.cfg["captcha_capture_enabled"]:
            return
        challenge = extract_captcha(event)
        if challenge is not None:
            await asyncio.to_thread(
                self.captcha_store.save, challenge, event, captured_at
            )
        elif "请点击图中第" in str(event.get("raw_message") or ""):
            logger.warning(
                "疑似验证码消息但解析失败，message 格式不支持："
                "message_id=%s message 类型=%s",
                event.get("message_id", "-"),
                type(event.get("message")).__name__,
            )

    async def run(self):
        await self.client.run()

    def stop(self):
        self.client.stop()


async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    cfg = load_config()
    logger.info("目标群：%s", cfg["group_id"])
    logger.info("私聊事件采集：%s", "开启" if cfg["private_capture_enabled"] else "关闭")
    logger.info("聊天事件目录：%s", cfg["output_dir"].resolve())
    logger.info("验证码样本目录：%s", cfg["captcha_output_dir"].resolve())
    logger.info("日志保留：%d 天", cfg["log_backup_days"])

    collector = LogCatch(cfg)
    try:
        await collector.run()
    finally:
        collector.stop()
