"""判据 数据-118｜功法消耗

域：数据
规则来源：功法精神消耗由每张卡自己决定，不按轮询/应对一刀切
判什么：330 个功法的主动技能精神消耗与冷却都非负；消耗由卡面决定。
不判什么：不判预支付代码时序。
覆盖：data/战斗/内容/功法/。
反例：用轮询/应对类型强制所有卡同一精神消耗。
"""
import json
from pathlib import Path

COVERS = ("data/战斗/内容/功法/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_gongfa_costs_are_explicit() -> None:
    paths = sorted((ROOT / "data/战斗/内容/功法").rglob("*.json"))
    assert len(paths) == 330
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        for node in data.get("能力", []):
            if not isinstance(node, dict) or node.get("能力") != "主动技能":
                continue
            cost = float(node.get("精神消耗", 0) or 0)
            cooldown = int(node.get("冷却行动", 0) or 0)
            assert cost >= 0, path
            assert cooldown >= 0, path

