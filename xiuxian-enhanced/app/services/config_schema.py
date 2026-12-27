# -*- coding: utf-8 -*-
"""主配置字段模型：校验语义与旧版 app/config.py 保持一致，供 UI 展示元数据。"""

import json
import re

CUSTOM_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")

REALM_TYPES = ("秘境", "秘域")
SECT_TASK_MODES = ("仅除魔令", "除魔令+宗门密令", "全部任务")
DEFAULT_STATES = ("闭关", "宗门闭关")
NOTIFY_MODES = ("group", "private")
ASSISTANT_BOUNTY_STRATEGIES = ("修为优先", "坊市价值优先")
ASSISTANT_REALM_PRIORITIES = (
    "未探索优先并高危补齐",
    "未探索优先",
    "高危优先",
)

DAILY_TASKS = {
    "checkin": "签到",
    "pill": "丹药领取",
    "bounty": "悬赏令",
    "sect": "宗门任务",
    "realm": "秘境/秘域",
}
DAILY_TIME_FIELDS = {f"task_{key}_time" for key in DAILY_TASKS}


def daily_task_time(cfg: dict, key: str) -> str:
    return cfg.get(f"task_{key}_time") or f'{cfg.get("daily_hour", 8):02d}:00'


# (字段名, 标签, 类型, 默认值, 说明, 是否敏感)
FIELD_DEFS: list[dict] = [
    {"name": "ws_url", "label": "WebSocket 地址", "type": "str",
     "default": "", "required": True,
     "desc": "LLBot OneBot 11 正向 WebSocket 地址，如 ws://<服务器地址>:3001"},
    {"name": "access_token", "label": "访问令牌", "type": "secret",
     "default": "", "required": False,
     "desc": "LLBot 配置了 token 时填写；留空表示无 token"},
    {"name": "group_id", "label": "修仙群群号", "type": "int",
     "default": None, "required": True, "min": 1, "desc": "目标 QQ 群号"},
    {"name": "self_qq", "label": "挂机号 QQ", "type": "qq",
     "default": None, "required": True, "desc": "启动时与登录号校对"},
    {"name": "bot_qq", "label": "小小机器人 QQ", "type": "qq",
     "default": None, "required": False,
     "desc": "用于过滤非小小消息；留空不过滤"},
    {"name": "assistant_qq", "label": "辅助机器人 QQ", "type": "qq_nullable",
     "default": None, "required": False,
     "desc": "用于接收辅助机器人的悬赏和秘域建议；留空时沿用原有挂机逻辑"},
    {"name": "assistant_bounty_strategy", "label": "悬赏选择策略", "type": "enum",
     "default": "修为优先", "choices": list(ASSISTANT_BOUNTY_STRATEGIES),
     "desc": "辅助机器人有响应时按修为或坊市实时价值选择悬赏"},
    {"name": "assistant_realm_priority", "label": "秘域策略优先级", "type": "priority",
     "default": list(ASSISTANT_REALM_PRIORITIES),
     "choices": list(ASSISTANT_REALM_PRIORITIES),
     "desc": "辅助方案不存在或不适用时按顺序尝试下一策略"},
    {"name": "assistant_wait_timeout", "label": "辅助响应等待（秒）", "type": "float",
     "default": 5.0, "min": 1, "max": 30,
     "desc": "超过此时间没有匹配建议时回退原有选择"},
    {"name": "admin_qq", "label": "管理员 QQ", "type": "qq",
     "default": None, "required": False,
     "desc": "验证码/坊市/药材通知接收人；留空则不发通知"},
    {"name": "captcha_notify_mode", "label": "验证码通知方式", "type": "enum",
     "default": "group", "choices": list(NOTIFY_MODES),
     "desc": "group 群聊 @管理员；private 私聊管理员"},
    {"name": "default_state", "label": "默认状态", "type": "enum",
     "default": "闭关", "choices": list(DEFAULT_STATES),
     "desc": "悬赏令、宗门任务及秘境或秘域探索结束后，空闲时进入的状态"},
    {"name": "realm_type", "label": "自动探索类型", "type": "enum_nullable",
     "default": "秘境", "choices": list(REALM_TYPES),
     "desc": "秘境/秘域共享每日次数；空（NULL）表示不自动探索"},
    {"name": "manual_secret_realm", "label": "手动秘域接管", "type": "bool",
     "default": True, "desc": "接管群内手动「探索秘域」返回的地图面板"},
    {"name": "manual_secret_realm_notice", "label": "接管提示", "type": "bool",
     "default": True, "desc": "接管结果在群内 @ 触发者简短提示"},
    {"name": "master_qq", "label": "师父 QQ", "type": "qq_nullable",
     "default": None, "required": False,
     "desc": "拜师后被传功 @ 对象；空表示关闭传功提醒"},
    {"name": "task_checkin_enabled", "label": "修仙签到", "type": "bool",
     "default": True, "desc": "定时执行签到"},
    {"name": "task_pill_enabled", "label": "宗门丹药领取", "type": "bool",
     "default": True, "desc": "定时领取宗门丹药"},
    {"name": "task_sect_enabled", "label": "宗门任务", "type": "bool",
     "default": True, "desc": "定时执行宗门任务"},
    {"name": "sect_task_mode", "label": "宗门任务模式", "type": "enum",
     "default": "除魔令+宗门密令", "choices": list(SECT_TASK_MODES),
     "desc": "仅除魔令：只执行除魔令；除魔令+宗门密令：与旧版一致；全部任务：刷出什么做什么"},
    {"name": "task_bounty_enabled", "label": "悬赏令", "type": "bool",
     "default": True, "desc": "定时执行悬赏令"},
    {"name": "task_realm_enabled", "label": "探索秘境/秘域", "type": "bool",
     "default": True, "desc": "按设置的开始时间自动探索"},
    {"name": "task_youlai_enabled", "label": "游历感悟", "type": "bool",
     "default": True, "desc": "开启后按日常面板冷却状态执行或安排游历"},
    {"name": "task_farm_enabled", "label": "灵田收取", "type": "bool",
     "default": True, "desc": "开启后按日常面板或成熟推送收取灵田"},
    {"name": "task_beichuangong_enabled", "label": "被传功提醒", "type": "bool",
     "default": True, "desc": "配置师父 QQ 后，冷却剩余 12 小时以内开始倒计时"},
    {"name": "daily_hour", "label": "日常检查小时", "type": "int",
     "default": 8, "min": 0, "max": 23,
     "desc": "北京时间整点检查日常和冷却，也是各任务留空时的开始时间"},
    *({"name": f"task_{key}_time", "label": f"{label}开始时间",
       "type": "time_nullable", "default": None, "desc": "北京时间，留空沿用日常检查时间"}
      for key, label in DAILY_TASKS.items()),
    {"name": "market_monitor", "label": "坊市监控默认开启", "type": "bool",
     "default": True, "desc": "启动时的坊市监控默认值；运行时可由指令/网页切换"},
    {"name": "bot_auto_start", "label": "Web 启动时自动运行", "type": "bool",
     "default": False,
     "desc": "Web 服务启动（含重启、开机自启）时自动启动机器人，无需到运行控制页手动操作；连接配置不完整时启动会失败，结果见 Web 日志"},
    {"name": "dual_cultivation", "label": "双修默认开启", "type": "bool",
     "default": False, "desc": "启动时双修调度默认值；运行时可切换"},
    {"name": "dual_time", "label": "双修时间", "type": "time",
     "default": "07:30", "desc": "HH:MM（24 小时制）"},
    {"name": "auto_gift_enabled", "label": "自动赠送灵石", "type": "bool",
     "default": False,
     "desc": "名单玩家 @挂机号 发送「接收码」时自动赠送满上限灵石；名单在「名单管理」页维护"},
    {"name": "send_interval", "label": "发送间隔（秒）", "type": "float",
     "default": 2.0, "min": 0.5, "max": 60, "desc": "OneBot 消息限速"},
    {"name": "api_timeout", "label": "API 回执超时（秒）", "type": "float",
     "default": 15, "min": 3, "max": 300, "desc": "OneBot API 等待回执"},
    {"name": "reply_timeout", "label": "回复等待超时（秒）", "type": "float",
     "default": 60, "min": 10, "max": 600, "desc": "等待小小回复"},
    {"name": "captcha_ai_enabled", "label": "验证码 AI 总开关", "type": "bool",
     "default": True, "desc": "关闭后遇验证码直接转人工"},
    {"name": "captcha_click_action", "label": "按钮点击 action", "type": "str",
     "default": "click_inline_keyboard_button",
     "desc": "OneBotButtonBridge 提供的原生回调按钮 action"},
    {"name": "reconnect_initial_seconds", "label": "重连初始间隔（秒）",
     "type": "int", "default": 5, "min": 1, "max": 600,
     "desc": "断线重连指数退避初始值"},
    {"name": "reconnect_max_seconds", "label": "重连最大间隔（秒）",
     "type": "int", "default": 60, "min": 1, "max": 3600,
     "desc": "断线重连指数退避上限"},
    {"name": "debug", "label": "调试日志", "type": "bool",
     "default": False, "desc": "输出 DEBUG 级别日志"},
    {"name": "log_file", "label": "日志文件路径", "type": "str",
     "default": "log/xiuxian.log",
     "desc": "相对项目根目录；部署类路径项由部署环境控制"},
    {"name": "log_backup_days", "label": "日志保留天数", "type": "int",
     "default": 30, "min": 1, "max": 3650, "desc": "每日切割后保留天数"},
]

SECRET_FIELDS = {f["name"] for f in FIELD_DEFS if f["type"] == "secret"}
FIELD_NAMES = {f["name"] for f in FIELD_DEFS}


class ConfigError(ValueError):
    """配置校验失败；message 面向用户展示。"""


def validate_field(name: str, value):
    """校验单个字段值（输入为表单字符串或原生类型），返回规范值。"""
    field = next((f for f in FIELD_DEFS if f["name"] == name), None)
    if field is None:
        raise ConfigError(f"未知配置字段：{name}")
    ftype = field["type"]

    if ftype == "bool":
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ("1", "true", "on", "是"):
            return True
        if text in ("0", "false", "off", "否", ""):
            return False
        raise ConfigError(f"{field['label']} 只能是 true 或 false")

    if ftype == "int":
        try:
            num = int(str(value).strip())
        except (TypeError, ValueError):
            raise ConfigError(f"{field['label']} 必须是整数")
        if "min" in field and num < field["min"]:
            raise ConfigError(f"{field['label']} 不能小于 {field['min']}")
        if "max" in field and num > field["max"]:
            raise ConfigError(f"{field['label']} 不能大于 {field['max']}")
        return num

    if ftype == "float":
        try:
            num = float(str(value).strip())
        except (TypeError, ValueError):
            raise ConfigError(f"{field['label']} 必须是数字")
        if "min" in field and num < field["min"]:
            raise ConfigError(f"{field['label']} 不能小于 {field['min']}")
        if "max" in field and num > field["max"]:
            raise ConfigError(f"{field['label']} 不能大于 {field['max']}")
        return num

    if ftype in ("qq", "qq_nullable"):
        text = str(value or "").strip()
        if not text:
            if ftype == "qq_nullable":
                return None
            if field.get("required"):
                raise ConfigError(f"{field['label']} 不能为空")
            return None
        if not text.isdigit():
            raise ConfigError(f"{field['label']} 只能是 QQ 号数字")
        return int(text)

    if ftype == "enum":
        text = str(value or "").strip()
        if not text and not field.get("required"):
            return field["default"]
        if text not in field["choices"]:
            raise ConfigError(
                f"{field['label']} 只能是 {'、'.join(field['choices'])}")
        return text

    if ftype == "enum_nullable":
        text = str(value or "").strip()
        if text == "":
            return None  # 明确区分「空/关闭」与默认值
        if text not in field["choices"]:
            raise ConfigError(
                f"{field['label']} 只能是 {'、'.join(field['choices'])} 或空")
        return text

    if ftype in ("time", "time_nullable"):
        text = str(value or "").strip()
        if ftype == "time_nullable" and (value is None or (isinstance(value, str) and not text)):
            return None
        if not re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", text):
            raise ConfigError(f"{field['label']} 必须是 HH:MM 格式")
        return text

    if ftype == "priority":
        if isinstance(value, (list, tuple)):
            items = [str(item).strip() for item in value]
        else:
            try:
                parsed = json.loads(str(value or ""))
            except (TypeError, ValueError, json.JSONDecodeError) as error:
                raise ConfigError(f"{field['label']} 格式不正确") from error
            if not isinstance(parsed, list):
                raise ConfigError(f"{field['label']} 必须是列表")
            items = [str(item).strip() for item in parsed]
        if (len(items) != len(field["choices"])
                or len(set(items)) != len(items)
                or set(items) != set(field["choices"])):
            raise ConfigError(
                f"{field['label']} 必须包含全部策略且不能重复")
        return items

    if ftype == "secret":
        text = str(value or "")
        if text and "\n" in text:
            raise ConfigError(f"{field['label']} 不能包含换行")
        return text

    # str
    text = str(value or "").strip()
    if field.get("required") and not text:
        raise ConfigError(f"{field['label']} 不能为空")
    return text


def validate_ws_url(value: str) -> str:
    if not str(value).startswith(("ws://", "wss://")):
        raise ConfigError("WebSocket 地址必须是 ws:// 或 wss:// 开头")
    return str(value)


def validate_full_config(values: dict) -> dict:
    """校验 values 中出现的字段并返回规范化结果；未出现的字段不校验、不填充。

    部分页面保存时只提交本页字段，未配置过的其他字段保持原状；
    机器人启动前由 runtime 对完整配置做最终校验。
    """
    result = {}
    for field in FIELD_DEFS:
        name = field["name"]
        if name in values:
            result[name] = validate_field(name, values[name])
    if "ws_url" in result:
        validate_ws_url(result["ws_url"])
    if ("reconnect_max_seconds" in result
            and "reconnect_initial_seconds" in result
            and result["reconnect_max_seconds"]
            < result["reconnect_initial_seconds"]):
        raise ConfigError("重连最大间隔不能小于初始间隔")
    return result
