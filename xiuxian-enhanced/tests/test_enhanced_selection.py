import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.parsers import (  # noqa: E402
    parse_assistant_bounty,
    parse_assistant_realm_routes,
    parse_bounty_list,
    select_assistant_bounty,
    select_assistant_realm_route,
)
from app.services.config_schema import validate_field  # noqa: E402


class EnhancedSelectionTests(unittest.TestCase):
    def setUp(self):
        self.bounty_panel = (
            "[悬赏壹](x)·甲任务\n成功率：100%\n基础奖励100修为\n"
            "[悬赏贰](x)·乙任务\n成功率：100%\n基础奖励200修为"
        )
        self.bounty_advice = (
            "悬赏壹「甲任务」\n可获修为:10亿\n完成奖励:甲[坊市实时价格:999万]\n"
            "悬赏贰「乙任务」\n可获修为:9亿\n完成奖励:乙[坊市实时价格:1万]"
        )

    def test_bounty_strategies(self):
        tasks = parse_bounty_list(self.bounty_panel)
        advice = parse_assistant_bounty(self.bounty_advice)
        self.assertEqual(
            select_assistant_bounty(tasks, advice, "修为优先").idx, 1)
        self.assertEqual(
            select_assistant_bounty(tasks, advice, "坊市价值优先").idx, 1)

    def test_realm_priority_skips_empty_unexplored_strategy(self):
        routes = parse_assistant_realm_routes(
            """方案甲 -|中·古藤谷 → 中·旧观遗址 → 高·断云崖
>高危优先
方案乙 -|低·望霞口 → 低·采露坡 → 中·古藤谷
>未探索（0/3处）
方案丙 -|低·望霞口 → 低·采露坡 → 高·断云崖
>未探索（0/3处） + 高危补齐"""
        )
        buttons = [{"label": label} for label in (
            "低·望霞口", "低·采露坡", "中·古藤谷", "中·旧观遗址",
            "中·灵泉眼", "高·断云崖")]
        selected, label = select_assistant_realm_route(
            routes, buttons,
            ["未探索优先并高危补齐", "未探索优先", "高危优先"])
        self.assertEqual(label, "方案甲")
        self.assertEqual(
            [button["label"] for button in selected],
            ["中·古藤谷", "中·旧观遗址", "高·断云崖"])

    def test_realm_priority_selects_unexplored_high_risk_fill(self):
        routes = parse_assistant_realm_routes(
            """A -|中·古藤谷 → 中·旧观遗址 → 高·断云崖
>高危优先
B -|低·望霞口 → 低·采露坡 → 中·古藤谷
>未探索（2/3处）
C -|低·望霞口 → 低·采露坡 → 高·断云崖
>未探索（2/3处） + 高危补齐"""
        )
        buttons = [{"label": label} for label in (
            "低·望霞口", "低·采露坡", "中·古藤谷", "中·旧观遗址",
            "中·灵泉眼", "高·断云崖")]
        selected, label = select_assistant_realm_route(
            routes, buttons,
            ["未探索优先并高危补齐", "未探索优先", "高危优先"])
        self.assertEqual(label, "C")
        self.assertEqual(selected[-1]["label"], "高·断云崖")

    def test_priority_config_requires_all_unique_items(self):
        value = ["高危优先", "未探索优先", "未探索优先并高危补齐"]
        self.assertEqual(validate_field("assistant_realm_priority", value), value)
        with self.assertRaises(ValueError):
            validate_field("assistant_realm_priority", ["高危优先"])


if __name__ == "__main__":
    unittest.main()
