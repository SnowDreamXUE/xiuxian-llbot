# -*- coding: utf-8 -*-
"""LLBot 消息文本解析"""

import re
from dataclasses import dataclass
from datetime import timedelta


@dataclass
class DailyStatus:
    state: str = "未知"          # 闭关中 / 宗门闭关中 / 空闲中
    signed: bool = False
    pill_done: bool = False
    sect_left: int = -1
    bounty_left: int = -1
    realm_done: bool = False     # 探索秘境/秘域：今日已探或次数用尽
    realm_left: int = -1         # 探索秘境/秘域剩余次数（-1 未识别）
    realm_total: int = 0         # 探索秘境/秘域每日总次数
    bounty_in_progress: bool = False  # 当前正在进行悬赏令
    realm_in_progress: bool = False   # 当前正在探索秘境
    dual_left: int = -1               # 双修剩余次数（-1 未识别）
    bond_dual_left: int = -1          # 羁绊双修剩余次数（-1 未识别）
    daily_complete: bool = False


@dataclass
class BountyTask:
    idx: int      # 悬赏壹=1 贰=2 叁=3
    rate: int     # 成功率 %
    reward: int   # 基础修为奖励
    name: str = ""  # 任务名称，旧格式可能无法识别时为空


@dataclass
class AssistantBountyTask:
    """辅助机器人对悬赏令的收益建议。"""

    idx: int
    name: str
    cultivation: int | None = None
    market_value: int | None = None


@dataclass
class AssistantRealmRoute:
    """辅助机器人给出的单条秘域路线。"""

    label: str
    places: tuple[str, ...]
    grades: tuple[str, ...] = ()
    description: str = ""
    unexplored_count: int = 0
    high_risk: bool = False
    high_risk_fill: bool = False


def get_message_text(data: dict) -> str:
    """提取 OneBot 文本、CQ 码及 LLBot Markdown 消息正文。"""
    message = data.get("message")

    if isinstance(message, list):
        text_parts = []
        markdown_parts = []
        for segment in message:
            if not isinstance(segment, dict):
                continue
            segment_type = segment.get("type")
            segment_data = segment.get("data") or {}
            if segment_type == "text":
                text_parts.append(str(segment_data.get("text") or ""))
            elif segment_type == "markdown":
                markdown_parts.append(str(segment_data.get("content") or ""))
        # LLBot 同时上报正文和 Markdown。保留富文本中的指令链接，避免重复解析。
        return "".join(markdown_parts).strip() or "".join(text_parts).strip()

    if isinstance(message, str):
        return re.sub(r"\[CQ:[^\]]+\]", "", message).strip()

    for key in ("text", "content"):
        value = data.get(key)
        if isinstance(value, str):
            return value.strip()

    return ""


def get_keyboard_buttons(event: dict) -> list[dict]:
    """提取 LLBot 与旧版键盘的按钮 ID、标签、回调数据及所属应用 ID。"""
    message = event.get("message")
    if not isinstance(message, list):
        return []

    buttons = []
    for segment in message:
        if not isinstance(segment, dict):
            continue
        kind = segment.get("type")
        if kind not in ("keyboard", "inline_keyboard"):
            continue
        keyboard = segment.get("data") or {}
        for row in keyboard.get("rows") or []:
            if not isinstance(row, dict):
                continue
            for button in row.get("buttons") or []:
                if not isinstance(button, dict) or button.get("id") in (None, ""):
                    continue
                render = button.get("render_data") or button
                action = button.get("action") or button
                if action.get("type") not in (None, 1, "1"):
                    continue
                buttons.append({
                    "id": button["id"],
                    "label": render.get("label"),
                    "data": action.get("data"),
                    "bot_appid": keyboard.get("bot_appid"),
                })
    return buttons


def _label_pattern(name: str) -> str:
    """匹配普通文本标签和 LLBot 生成的 Markdown 链接标签。"""
    return rf"(?:{re.escape(name)}|\[{re.escape(name)}\]\([^)]*\))"


def parse_daily(text: str) -> DailyStatus:
    st = DailyStatus()
    m = re.search(r"当前状态[：:]\s*(\S+)", text)
    if m:
        st.state = m.group(1).strip()

    signed_label = _label_pattern("修仙签到")
    pill_label = _label_pattern("宗门丹药领取")
    st.signed = bool(re.search(rf"✅\s*{signed_label}(?:[：:]|$)", text))
    st.pill_done = bool(re.search(rf"✅\s*{pill_label}(?:[：:]|$)", text))

    sect_label = _label_pattern("宗门任务")
    # 兼容「宗门任务：进行中，剩 3/4 次」等带状态前缀的行
    m = re.search(rf"{sect_label}[：:][^\n]*?剩\s*(\d+)\s*/\s*4", text)
    if m:
        st.sect_left = int(m.group(1))

    bounty_labels = "|".join(
        _label_pattern(name)
        for name in ("悬赏令刷新", "悬赏令结算", "悬赏令")
    )
    m = re.search(rf"(?:{bounty_labels})[：:][^\n]*?剩\s*(\d+)\s*/\s*3", text)
    if m:
        st.bounty_left = int(m.group(1))

    # 秘境/秘域次数一起计算；未完成行显示「剩 N 次」（旧格式「剩 N/M 次」），
    # 完成后显示「今日已探」。合并标签存在带空格变体（探索秘境 /探索秘域 ），
    # 也兼容单独「探索秘境」「探索秘域」标签（含 Markdown 链接形式）
    realm_combined = r"探索秘境\s*/\s*探索秘域"
    realm_labels = "|".join([
        rf"(?:{realm_combined}\s*|\[{realm_combined}\s*\]\([^)]*\))",
        _label_pattern("探索秘境"),
        _label_pattern("探索秘域"),
    ])
    st.realm_done = bool(
        re.search(rf"✅\s*(?:{realm_labels})\s*[：:]\s*今日已探", text)
    )
    m = re.search(
        rf"(?:{realm_labels})\s*[：:]\s*剩\s*(\d+)(?:\s*/\s*(\d+))?\s*次",
        text)
    if m:
        st.realm_left = int(m.group(1))
        if m.group(2):
            st.realm_total = int(m.group(2))
    if st.realm_done:
        st.realm_left = 0
    elif st.realm_left == 0:
        st.realm_done = True
    st.bounty_in_progress = st.state.startswith("悬赏令")
    st.realm_in_progress = st.state.startswith(("探索秘境", "探索秘域"))

    # 双修与羁绊双修剩余次数（「羁绊双修」包含「双修」子串，用可选前缀分组区分）
    dual_pattern = (
        rf"(?P<bond>羁绊)?{_label_pattern('双修')}"
        rf"\s*[：:][^\n]*?剩\s*(?P<left>\d+)\s*/\s*\d+"
    )
    for m in re.finditer(dual_pattern, text):
        if m.group("bond"):
            st.bond_dual_left = int(m.group("left"))
        else:
            st.dual_left = int(m.group("left"))

    st.daily_complete = (
        st.signed
        and st.pill_done
        and st.sect_left == 0
        and st.bounty_left == 0
        and st.realm_done
    )
    return st


def daily_summary(st: DailyStatus) -> str:
    if st.realm_done:
        realm_part = "秘境=✅"
    elif st.realm_left >= 0:
        realm_part = (
            f"秘境剩={st.realm_left}/{st.realm_total}"
            if st.realm_total else f"秘境剩={st.realm_left}"
        )
    else:
        realm_part = "秘境=❌"
    return (
        f"状态={st.state} 签到={'✅' if st.signed else '❌'} "
        f"丹药={'✅' if st.pill_done else '❌'} "
        f"宗门任务剩={st.sect_left}/4 悬赏剩={st.bounty_left}/3 "
        f"{realm_part}"
    )


# 宗门任务类型（任务名在【】中，字段名可能为「当前任务」或「当前接取」）
TASK_TYPES = ("除魔令", "宗门密令", "九转仙丹", "坊市通告", "仗义疏财")


def parse_task_type(text: str):
    """返回任务类型名；未识别返回 None"""
    for t in TASK_TYPES:
        if f"【{t}】" in text:
            return t
    return None


def parse_bounty_list(text: str):
    """解析「🌠·天机悬赏令🌠」任务列表 → [BountyTask]"""
    tasks = []
    marker = (
        r"(?:悬赏(?P<plain>[壹贰叁])|"
        r"\[悬赏(?P<link>[壹贰叁])\]\([^)]*\))"
        r"\s*[·•・]"
    )
    marks = list(re.finditer(marker, text))
    num_map = {"壹": 1, "贰": 2, "叁": 3}
    for i, m in enumerate(marks):
        seg = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        r_rate = re.search(r"成功率[：:]\s*(\d+)\s*%", seg)
        r_reward = re.search(r"基础奖励[：:]?\s*(\d+)\s*修为", seg)
        if r_rate and r_reward:
            numeral = m.group("plain") or m.group("link")
            first_line = next((line.strip() for line in seg.splitlines()
                               if line.strip()), "")
            first_line = re.sub(r"^[-：:]+", "", first_line).strip()
            tasks.append(
                BountyTask(num_map[numeral], int(r_rate.group(1)),
                           int(r_reward.group(1)), first_line)
            )
    return tasks


def _parse_amount(text: str, unit: str | None = None) -> int | None:
    """将辅助消息中的亿/万等收益换算为整数，便于比较。"""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if unit == "亿":
        value *= 100_000_000
    elif unit == "万":
        value *= 10_000
    return int(value)


def parse_assistant_bounty(text: str) -> list[AssistantBountyTask]:
    """解析辅助机器人悬赏建议，支持任意数量的悬赏条目。"""
    marker = re.compile(
        r"悬赏(?P<idx>[壹贰叁肆伍陆柒捌玖拾一二三四五六七八九十\d]+)"
        r"\s*[「『【](?P<name>[^」』】\n]+)[」』】]"
    )
    numeral_map = {
        "壹": 1, "贰": 2, "叁": 3, "肆": 4, "伍": 5,
        "陆": 6, "柒": 7, "捌": 8, "玖": 9, "拾": 10,
        "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
        "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
    }
    marks = list(marker.finditer(text))
    result: list[AssistantBountyTask] = []
    for index, mark in enumerate(marks):
        segment = text[mark.end(): marks[index + 1].start()
                        if index + 1 < len(marks) else len(text)]
        cultivation_match = re.search(
            r"可获修为[^：:]*[：:]\s*([\d.]+)\s*(亿|万)?", segment)
        value_match = re.search(
            r"坊市实时价格[：:]\s*([\d.]+)\s*万", segment)
        raw_index = mark.group("idx")
        idx = int(raw_index) if raw_index.isdigit() else numeral_map.get(raw_index)
        if idx is None:
            continue
        result.append(AssistantBountyTask(
            idx=idx,
            name=mark.group("name").strip(),
            cultivation=(
                _parse_amount(cultivation_match.group(1), cultivation_match.group(2))
                if cultivation_match else None
            ),
            market_value=(
                _parse_amount(value_match.group(1), "万")
                if value_match else None
            ),
        ))
    return result


def parse_assistant_realm_routes(text: str) -> list[AssistantRealmRoute]:
    """解析辅助机器人秘域路线，候选数量不固定。"""
    marker = re.compile(
        r"(?m)^\s*(?P<label>[^\s|]+)\s*-\|\s*"
        r"(?P<path>[^\n]+)"
    )
    marks = list(marker.finditer(text))
    routes: list[AssistantRealmRoute] = []
    for index, mark in enumerate(marks):
        segment = text[mark.end(): marks[index + 1].start()
                        if index + 1 < len(marks) else len(text)]
        path_parts = [part.strip() for part in re.split(
            r"\s*(?:→|->|➜|＞)\s*", mark.group("path")) if part.strip()]
        grades = tuple(part.split("·", 1)[0].strip()
                       if "·" in part else "" for part in path_parts)
        places = tuple(part.split("·", 1)[-1].strip() for part in path_parts)
        if not places:
            continue
        description_lines = [
            line.strip().lstrip("> ") for line in segment.splitlines()
            if line.strip().startswith(">")
        ]
        description = " ".join(description_lines) or segment.replace("\n", " ")
        unexplored_match = re.search(r"未探索\s*[（(]\s*(\d+)\s*/", description)
        routes.append(AssistantRealmRoute(
            label=mark.group("label"),
            places=places,
            grades=grades,
            description=description,
            unexplored_count=int(unexplored_match.group(1))
            if unexplored_match else 0,
            high_risk="高危优先" in description,
            high_risk_fill="高危补齐" in description,
        ))
    return routes


def select_assistant_bounty(
        tasks: list[BountyTask], suggestions: list[AssistantBountyTask],
        strategy: str) -> BountyTask | None:
    """选择名称、编号均与当前面板匹配且收益字段完整的推荐悬赏。"""
    task_by_index = {task.idx: task for task in tasks}
    ranked = []
    for suggestion in suggestions:
        task = task_by_index.get(suggestion.idx)
        if (task is None or not task.name
                or task.name != suggestion.name):
            continue
        if strategy == "修为优先" and suggestion.cultivation is not None:
            ranked.append((suggestion.cultivation, -task.idx, task))
        elif strategy == "坊市价值优先" and suggestion.market_value is not None:
            ranked.append((suggestion.market_value, -task.idx, task))
    return max(ranked, default=(None, None, None))[-1]


def _match_route_buttons(route: AssistantRealmRoute, buttons):
    """按难度和地点前缀匹配完整路线，拒绝地点重复和非选区按钮。"""
    if len(route.places) != 3:
        return None
    matched = []
    used = set()
    for index, place in enumerate(route.places):
        candidates = [
            button for button in buttons
            if str(button.get("label") or "").startswith(("低·", "中·", "高·"))
            and str(button.get("label") or "").split("·", 1)[-1].startswith(place)
            and (not route.grades or str(button.get("label") or "").startswith(
                f"{route.grades[index]}·"))
        ]
        if len(candidates) != 1 or id(candidates[0]) in used:
            return None
        used.add(id(candidates[0]))
        matched.append(candidates[0])
    grades = [str(button["label"]).split("·", 1)[0] for button in matched]
    if grades.count("高") > 1:
        return None
    return matched


def select_assistant_realm_route(
        routes: list[AssistantRealmRoute], buttons,
        priorities: list[str]) -> tuple[list[dict] | None, str | None]:
    """按设置的秘域策略顺序选择第一个完整且符合面板约束的方案。"""
    usable = [(route, _match_route_buttons(route, buttons))
              for route in routes]
    usable = [(route, matched) for route, matched in usable
              if matched is not None]
    if not usable:
        return None, None
    for priority in priorities:
        if priority == "未探索优先并高危补齐":
            candidates = [
                (route, matched) for route, matched in usable
                if route.unexplored_count > 0 and route.high_risk_fill
            ]
            if candidates:
                route, matched = max(
                    candidates, key=lambda item: (item[0].unexplored_count,
                                                  item[0].label))
                return matched, route.label
        elif priority == "未探索优先":
            candidates = [(route, matched) for route, matched in usable
                          if route.unexplored_count > 0]
            if candidates:
                route, matched = max(
                    candidates, key=lambda item: (item[0].unexplored_count,
                                                  item[0].label))
                return matched, route.label
        elif priority == "高危优先":
            candidates = [(route, matched) for route, matched in usable
                          if route.high_risk]
            if candidates:
                route, matched = max(
                    candidates, key=lambda item: item[0].label)
                return matched, route.label
    return None, None


def parse_minutes(text: str):
    """解析任务回复中的预计耗时，兼容「预计时间」和「预计耗时」。"""
    m = re.search(r"预计(?:时间|耗时)[：:]\s*(\d+(?:\.\d+)?)\s*分钟", text)
    return float(m.group(1)) if m else None


def parse_realm_entry(text: str):
    """解析「探索秘境」进入回复 → (是否进入, 秘境名, 探索分钟数)

    标题与时长标签持续变化（秘境昭告/通告/诏令/启程/妖域通牒；
    探索时长/勘历天时/蚀时探索/妖时流转…），因此按固定结构识别：
    进入行「道友已…：<地点>」判定进入成功；时长行「⏳ …：N分钟」
    尽力解析，未识别到时返回 None，由调用方使用默认时长。
    """
    realm_name = None
    m = re.search(r"道友已[^\n：:]*[：:]\s*(\S+)", text)
    if m:
        realm_name = m.group(1)
    m = re.search(r"⏳[^\n：:]*[：:]\s*(\d+(?:\.\d+)?)\s*分钟", text)
    minutes = float(m.group(1)) if m else None
    return realm_name is not None, realm_name, minutes


def parse_secret_domain_entry(text: str):
    """解析「秘域出发」进入回复 → (是否进入, 域名, 探索分钟数)

    进入行「道友已入【东玄域】」判定进入成功；
    时长行「约 66 分钟后可发『秘域结算』」尽力解析，未识别时返回 None。
    """
    m = re.search(r"道友已入【(.*?)】", text)
    if not m:
        return False, None, None
    domain_name = m.group(1)
    m = re.search(r"约\s*(\d+(?:\.\d+)?)\s*分钟", text)
    minutes = float(m.group(1)) if m else None
    return True, domain_name, minutes


def parse_cooldown_seconds(text: str):
    """「时间还没到，还有 58 秒」→ 58"""
    m = re.search(r"还有\s*(\d+)\s*秒", text)
    return int(m.group(1)) if m else 60


def _parse_cooldown_line(text: str, name: str):
    """解析日常清单中冷却类任务行 → ("ready"|"cooldown"|None, timedelta|None)
    格式示例：
      ✅ 游历感悟：可外出游历
      ⏳ 游历感悟：约 46小时23分后可游历
      ⏳ 灵田收取：成长中，还需 24.0 小时
    """
    label = rf"(?:{re.escape(name)}|\[{re.escape(name)}\]\([^)]*\))"
    m = re.search(rf"[✅⏳❌]\s*{label}[：:][^\n]*", text)
    if not m:
        return None, None
    line = m.group(0)
    if name == "游历感悟" and "可外出游历" in line:
        return "ready", None
    if name in ("灵田收取",) and ("成长中" not in line and "还需" not in line):
        return "ready", None
    h = re.search(r"(\d+(?:\.\d+)?)\s*小时", line)
    mi = re.search(r"(\d+)\s*分", line)
    if h or mi:
        td = timedelta(
            hours=float(h.group(1)) if h else 0,
            minutes=int(mi.group(1)) if mi else 0,
        )
        return "cooldown", td
    return None, None


def parse_youlai(text: str):
    """游历感悟行 → ("ready"|"cooldown"|None, timedelta|None)"""
    return _parse_cooldown_line(text, "游历感悟")


def parse_beichuangong(text: str):
    """被传功行（拜师后替代游历感悟）→ ("ready"|"cooldown"|None, timedelta|None)
    格式示例：
      ⏳ 被传功：22小时7分 后可再被传功
      ⏳ [被传功](...) ：44小时58分42秒 后可再被传功
    """
    label = _label_pattern("被传功")
    m = re.search(rf"([✅⏳❌])[^\S\n]*{label}[^\S\n]*[：:]([^\n]*)", text)
    if not m:
        return None, None
    marker, line = m.groups()
    h = re.search(r"(\d+(?:\.\d+)?)\s*小时", line)
    mi = re.search(r"(\d+)\s*分", line)
    seconds = re.search(r"(\d+)\s*秒", line)
    if h or mi or seconds:
        td = timedelta(
            hours=float(h.group(1)) if h else 0,
            minutes=int(mi.group(1)) if mi else 0,
            seconds=int(seconds.group(1)) if seconds else 0,
        )
        return "cooldown", td
    if marker == "✅":
        return "ready", None
    return None, None


def parse_farm(text: str):
    """灵田收取行 → ("ready"|"cooldown"|None, timedelta|None)"""
    return _parse_cooldown_line(text, "灵田收取")


# 物品名中可能夹带零宽字符（如 五火‌七禽扇），清理后作为状态键与显示
_ZERO_WIDTH = "\u200b\u200c\u200d\ufeff"


def _parse_market_name(value: str) -> str:
    """提取坊市 Markdown 链接标题；旧格式没有链接时保留原文本。"""
    m = re.search(r"\[([^\]]+)\]\([^)]*\)", value)
    name = m.group(1) if m else value
    return name.translate(str.maketrans("", "", _ZERO_WIDTH)).strip()


def parse_herb_backpack(text: str):
    """解析「药材背包」回复的当前页药材 → [(名称, 数量)]

    行格式：玉髓芝 - 数量：1 炼金 | 坊市数据 | 快速上架
    名称可能为 Markdown 链接（复用坊市名称清洗）；
    仅解析带「数量：N」的药材行，品阶表头与分页行自然跳过。
    """
    result = []
    for line in text.splitlines():
        m = re.match(r"^\s*(.+?)\s*-\s*数量[：:]\s*(\d+)", line.strip())
        if not m:
            continue
        name = _parse_market_name(m.group(1))
        if name:
            result.append((name, int(m.group(2))))
    return result


def parse_market_favorites(text: str):
    """解析「坊市查看装备/技能」回复中的收藏物品（⭐ 置顶行）→ [(名称, 有货, 价格)]
    有货行：⭐价格:600万 无上仙器 防具 [苦难行衣](...)
    无货行：⭐无货 无上仙器 防具 [苦难行衣](...)
    无 ⭐ 前缀的普通 listing 行忽略
    """
    result = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("⭐"):
            continue

        name = price = None
        m = re.match(r"⭐\s*价格[：:]\s*(\S+)\s+(\S+)\s+(.*)$", line)
        if m:
            price = m.group(1)
            name = m.group(3)
        else:
            m = re.match(r"⭐\s*无货\s+(\S+)\s+(.*)$", line)
            if m:
                name = m.group(2)

        if name is None:
            continue

        name = _parse_market_name(name)
        if name:
            result.append((name, price is not None, price))
    return result

