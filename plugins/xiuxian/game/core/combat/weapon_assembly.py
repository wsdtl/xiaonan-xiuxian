"""武器入场装配：把武器实体的攻魂系数与常驻效果摊进战斗属性。

这是「武器 → 战斗属性」的唯一装配入口，character / companion / enemy 三个领域
组装 CombatantSpec 时共用，不再各自写一遍攻魂派生与效果摊入。

纯计算：不读数据库、不写状态，只接收已取好的武器实体字段，返回派生结果。

用法示例：

    attack_ratio, soul_ratio, increments = assemble_weapon_attack(
        coefficients=require_mapping(weapon.get("攻魂系数"), "..."),
        affinity_value=float(affinity.get(weapon_id, 1.0)),
        weapon_level=int(level),
        effects=require_mapping(weapon.get("效果"), "..."),
    )
    for name, value in increments.items():
        attributes[name] = float(attributes.get(name, 0.0)) + value
"""

from __future__ import annotations

from collections.abc import Mapping

#: 武器每级成长折合的固定属性增量（等级 - 1 后每级 0.30）。
_WEAPON_GROWTH_PER_LEVEL = 0.30


def assemble_weapon_attack(
    coefficients: Mapping[str, object],
    affinity_value: float,
    weapon_level: int,
    effects: Mapping[str, object],
    *,
    attack_default: float = 0.0,
) -> tuple[float, float, dict[str, float]]:
    """算武器的攻魂倍率与效果属性增量。

    ``attack_ratio`` / ``soul_ratio`` 是「攻击 / 神识」的攻魂倍率（系数 × 亲和）；
    ``increments`` 是常驻效果逐项 `(效果值 + 等级成长) × 亲和` 的属性增量，不含
    与当前属性的累加——由调用方决定如何摊进自己的 attributes。

    ``attack_default`` 只在敌方灵兽等「无亲和修正」的构筑里改成 1.0；常规武器
    走亲和修正时保持 0.0。
    """

    attack_ratio = float(coefficients.get("攻击", attack_default)) * affinity_value
    soul_ratio = float(coefficients.get("神识", 0.0)) * affinity_value
    weapon_growth = max(0, weapon_level - 1) * _WEAPON_GROWTH_PER_LEVEL
    increments = {
        str(name): (float(value) + weapon_growth) * affinity_value
        for name, value in effects.items()
    }
    return attack_ratio, soul_ratio, increments
