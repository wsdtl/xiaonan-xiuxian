"""判据 数据-116｜战丹强度

域：数据
规则来源：64 颗战丹按 1~4 强度使用统一效果档位
判什么：回复、伤害、行动条、追加攻击、复活、转移资源、事件数值、状态加成按强度取值。
不判什么：不判具体战斗平衡与条件是否触发。
覆盖：data/物品/内容/丹药/战丹/。
反例：高强度的回复百分比反而低于低强度。
"""
import json
from pathlib import Path

COVERS = ("data/物品/内容/丹药/战丹/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]

RECOVERY = {1: 15, 2: 20, 3: 25, 4: 30}
DAMAGE = {1: 50, 2: 60, 3: 70, 4: 80}
ACTION = {1: 15, 2: 18, 3: 22, 4: 26}
COOLDOWN = {1: 1, 2: 1, 3: 2, 4: 2}
APPEND = {1: 0.4, 2: 0.5, 3: 0.6, 4: 0.7}
REVIVE_HP = {1: 20, 2: 25, 3: 30, 4: 35}
REVIVE_SP = {1: 10, 2: 15, 3: 20, 4: 25}
TRANSFER = {1: 10, 2: 15, 3: 20, 4: 25}
EVENT_VALUE = {1: 40, 2: 50, 3: 60, 4: 70}
BUFF = {1: 0.15, 2: 0.2, 3: 0.25, 4: 0.3}


def test_war_pill_strength_tiers() -> None:
    paths = sorted((ROOT / "data/物品/内容/丹药/战丹").glob("*.json"))
    assert len(paths) == 64
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        strength = int(data.get("强度") or 0)
        assert strength in RECOVERY, path
        for effect in (data["使用效果"]["监听"][0].get("效果") or []):
            ability = str(effect.get("能力"))
            if ability == "恢复资源":
                value = effect.get("数值")
                if isinstance(value, dict) and "百分比" in value:
                    assert value["百分比"] == RECOVERY[strength], path
            elif ability == "造成伤害":
                value = effect.get("数值")
                if isinstance(value, dict) and "百分比" in value:
                    assert value["百分比"] == DAMAGE[strength], path
            elif ability == "修改行动条":
                assert effect.get("数值") == ACTION[strength], path
            elif ability == "修改技能冷却":
                assert effect.get("数值") == COOLDOWN[strength], path
            elif ability == "追加攻击":
                assert effect.get("威力倍率") == APPEND[strength], path
            elif ability == "复活":
                assert effect.get("血气百分比") == REVIVE_HP[strength], path
                assert effect.get("精神百分比") == REVIVE_SP[strength], path
            elif ability == "转移资源":
                assert effect.get("数值") == TRANSFER[strength], path
            elif ability == "修改事件数值" and effect.get("方式") == "乘算":
                assert effect.get("数值") == EVENT_VALUE[strength], path
            elif ability == "添加状态":
                attributes = (effect.get("状态") or {}).get("属性") or {}
                if "攻击" in attributes:
                    assert attributes["攻击"] == BUFF[strength], path
                if "防御" in attributes:
                    assert attributes["防御"] == BUFF[strength], path
