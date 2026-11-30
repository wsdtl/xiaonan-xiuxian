"""人物、道侣和活动回执的资源与属性投影。"""

from __future__ import annotations

from collections.abc import Mapping

from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.panel import CharacterPanel, ResourcePanel

from .presentation import display_number

def resource_values(
    amounts: Mapping[str, int | float],
    caps: Mapping[str, int | float],
    panel: ResourcePanel,
) -> list[dict[str, str]]:
    rows = []
    for field in panel.fields(amounts):
        cap = caps.get(field.cap_attribute, 0)
        rows.append({
            "名称": markdown_literal(field.name),
            "数值": display_number(amounts[field.name]),
            "上限": display_number(cap) if cap > 0 else "",
        })
    return rows


def panel_values(
    resources: Mapping[str, int | float],
    attributes: Mapping[str, int | float],
    panel: CharacterPanel,
) -> dict[str, object]:
    return {
        "资源": resource_values(resources, attributes, panel.resources),
        "属性": [
            {"名称": markdown_literal(name), "数值": display_number(attributes[name])}
            for name in panel.base_attributes
            if name in attributes
        ],
    }
