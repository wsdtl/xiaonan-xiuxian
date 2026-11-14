"""判据 战斗-167｜群体内容

域：战斗 / 内容
规则来源：已设计的真实构筑每套至少一张群体功法，占位构筑不填
判什么：600001–600008 各有一张功法带选择全部/最多目标/群体衰减
不判什么：不判具体平衡与命中数
覆盖：data/战斗/内容/构筑/、data/战斗/内容/功法/
反例：只有机制没有玩家群攻内容
"""
import json
from pathlib import Path

COVERS = ("data/战斗/内容/构筑/", "data/战斗/内容/功法/")
ALWAYS = False
ROOT = Path("data/战斗/内容")


def _group_cards():
    result = {}
    for bid in [f"6000{i:02d}" for i in range(1, 11)]:
        build_path = next((ROOT / "构筑").glob(bid + "-*.json"))
        build = json.loads(build_path.read_text(encoding="utf-8"))
        for cid in build["功法"]:
            card_path = next((ROOT / "功法").rglob(cid + "-*.json"))
            card = json.loads(card_path.read_text(encoding="utf-8"))

            def walk(node) -> bool:
                if isinstance(node, dict):
                    if (
                        node.get("能力") == "造成伤害"
                        and isinstance(node.get("目标"), dict)
                        and node["目标"].get("选择全部")
                        and int(node.get("最多目标", 0) or 0) > 0
                        and float(node.get("群体衰减", 1.0) or 1.0) < 1.0
                    ):
                        return True
                    return any(walk(value) for value in node.values())
                if isinstance(node, list):
                    return any(walk(value) for value in node)
                return False

            if walk(card.get("能力")):
                result[bid] = cid
                break
    return result


def test_eight_real_builds_have_group_content() -> None:
    cards = _group_cards()
    assert set(cards) == {f"6000{i:02d}" for i in range(1, 11)}, cards
