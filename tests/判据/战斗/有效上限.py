"""判据 战斗-144｜有效上限

域：战斗
规则来源：属性最高值是有效上限，派生完成后统一截断
判什么：暴击率/闪避率/速度/命中率/暴击伤害按定义截断。
不判什么：不判具体伤害与状态触发。
覆盖：game/core/combat/effective.py、data/战斗/定义/属性.json。
反例：每个判定各写一套上限。
"""
import json
from pathlib import Path

from game.core.combat.effective import EffectiveLimits

COVERS = ("game/core/combat/effective.py", "data/战斗/定义/属性.json")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_effective_limits_follow_attribute_definitions() -> None:
    definitions = json.loads((ROOT / "data/战斗/定义/属性.json").read_text(encoding="utf-8"))
    limits = EffectiveLimits.from_definitions(definitions)
    result = limits.apply(
        {
            "暴击率": 150,
            "闪避率": 120,
            "速度": 360,
            "命中率": 260,
            "暴击伤害": 700,
        }
    )
    assert result["暴击率"] == 100
    assert result["闪避率"] == 80
    assert result["速度"] == 300
    assert result["命中率"] == 200
    assert result["暴击伤害"] == 500
