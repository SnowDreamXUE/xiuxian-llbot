# -*- coding: utf-8 -*-
"""Parse LLBot group events and captcha challenge fields."""

import json
import logging
import re


logger = logging.getLogger("logcatch")


def decode_event(raw):
    """Decode one websocket frame into an event object, or return None."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    try:
        event = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        logger.warning("收到非 JSON 消息，已忽略：%s", str(raw)[:300])
        return None
    if not isinstance(event, dict) or not event.get("post_type"):
        return None
    return event


def is_group_event(event: dict, group_id: int) -> bool:
    try:
        return int(event.get("group_id")) == group_id
    except (TypeError, ValueError):
        return False


def is_private_event(event: dict) -> bool:
    """判断是否为 OneBot v11 私聊消息事件（不区分好友/群临时/其他）。"""
    return (
        event.get("post_type") == "message"
        and event.get("message_type") == "private"
    )


def event_user_id(event: dict):
    """取私聊事件中的对方 QQ 号，优先事件顶层的 user_id。"""
    candidates = [event.get("user_id")]
    sender = event.get("sender")
    if isinstance(sender, dict):
        candidates.append(sender.get("user_id"))
    for candidate in candidates:
        try:
            return int(candidate)
        except (TypeError, ValueError):
            continue
    return None


def extract_captcha(event: dict):
    """Extract image, prompt and visible options from an LLBot captcha."""
    if event.get("post_type") != "message":
        return None
    message = event.get("message")
    if not isinstance(message, list):
        return None

    markdown = None
    keyboard = None
    for segment in message:
        if not isinstance(segment, dict):
            continue
        data = segment.get("data") or {}
        if segment.get("type") == "markdown":
            markdown = str(data.get("content") or "")
        elif segment.get("type") in ("keyboard", "inline_keyboard"):
            keyboard = data
    if not markdown or not isinstance(keyboard, dict):
        return None

    image_match = re.search(r"!\[[^\]]*\]\((https?://[^)\s]+)\)", markdown)
    target_match = re.search(r"请点击图中第\s*(\d+)\s*个表情", markdown)
    if not image_match or not target_match:
        return None

    options = []
    for row in keyboard.get("rows") or []:
        if not isinstance(row, dict):
            continue
        for button in row.get("buttons") or []:
            if not isinstance(button, dict):
                continue
            # 兼容 LLBot 直接挂 label 与 QQ 官方嵌套 render_data.label 两种结构
            render = button.get("render_data") or button
            label = render.get("label")
            if label is None and isinstance(render.get("visited_label"), dict):
                label = render["visited_label"].get("label")
            if label is not None:
                options.append(str(label))
    if not options:
        return None

    return {
        "image_url": image_match.group(1),
        "question": target_match.group(0),
        "target_index": int(target_match.group(1)),
        "options": options,
    }
