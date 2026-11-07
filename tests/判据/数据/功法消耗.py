"""判据 数据-118｜功法消耗

域：数据
规则来源：轮询主动技能当前不消耗精神；应对功法必须有精神消耗
判什么：330 个主动技能冷却非负；轮询精神消耗为 0；3 个应对精神消耗大于 0。
不判什么：不判预支付代码时序。
覆盖：data/战斗/内容/功法/。
反例：轮询技能偷偷加精神消耗，却没有预支付判据。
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
            if data.get("功法类型") == "应对":
                assert cost > 0, path
            else:
                assert cost == 0, path
