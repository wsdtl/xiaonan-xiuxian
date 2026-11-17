"""先天灵宝激活结果的公共结算投影。

载荷字段由 InnateTreasureActivation 所属包提供，调用方共用序列化与展示规则。"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from .contracts import InnateTreasure, InnateTreasureActivation, InnateTreasureEffect


def activation_from_payload(
    value: object,
    label: str,
    require_mapping: Callable[[object, str], Mapping[str, object]],
    text: Callable[[object, str], str],
) -> InnateTreasureActivation | None:
    """从结算载荷还原激活结果；字段契约与公共投影由先天灵宝管理。"""

    if value is None:
        return None
    raw = require_mapping(value, f"{label }.先天灵宝")
    return InnateTreasureActivation(
        text(raw.get("编号"), f"{label }.先天灵宝.编号"),
        text(raw.get("名称"), f"{label }.先天灵宝.名称"),
        text(raw.get("权柄"), f"{label }.先天灵宝.权柄"),
        text(raw.get("结果"), f"{label }.先天灵宝.结果"),
    )


def activation_payload(
    activation: InnateTreasureActivation | None,
) -> dict[str, str] | None:
    """把激活结果转成结算载荷；本回合没有激活时返回 `None`。"""

    if activation is None:
        return None
    return {
        "编号": activation.treasure_id,
        "名称": activation.name,
        "权柄": activation.authority,
        "结果": activation.summary,
    }


def effect_text(effect: InnateTreasureEffect) -> str:
    """展示灵宝效果数值。

    按比例、数量、次数、进度的顺序取首个声明字段；比例展示百分数，其余展示原值。
    """

    for field, suffix in (("比例", "%"), ("数量", ""), ("次数", ""), ("进度", "")):
        if effect.values.get(field) is None:
            continue
        raw = effect.values[field]
        shown = str(int(round(float(raw) * 100))) + suffix if suffix else str(raw)
        return (effect.ability + " " + shown).strip()
    return effect.ability.strip()


def treasure_line(treasure: InnateTreasure) -> str:
    """「灵宝名 · 能力摘要」——页面与回复里描述一件灵宝加成的那一句。"""

    summary = effect_text(treasure.effect)
    return (treasure.name + " · " + summary) if summary else treasure.name


__all__ = [
    "activation_from_payload",
    "activation_payload",
    "effect_text",
    "treasure_line",
]
