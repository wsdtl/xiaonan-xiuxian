"""灵田与灵脉的 Markdown 字段。"""

from __future__ import annotations


from message.md_templates import markdown_literal
from plugins.xiuxian.game.core.sect_production import SectProductionResult, SectProductionView

from ..presentation import format_duration, item_reference

_TERRAIN_PREFIX = "灵植-"


def _terrain_name(pool: str) -> str:
    """产出池名还原为地形名。"""

    return str(pool).removeprefix(_TERRAIN_PREFIX).removeprefix("灵矿-")


def viewed_values(view: SectProductionView, *, plain_text: bool = False) -> dict[str, object]:
    """投影灵田事实，固定标签、单位和空态交给 Markdown 模板。"""

    kind = view.facility.kind
    terrain = _terrain_name(view.terrain)
    return {
        "设施": kind,
        "可操作": view.can_collect,
        "灵田": kind == "灵田",
        "周期": format_duration(view.facility.period_seconds),
        "已开启": view.started,
        "待结算轮数": view.pending_cycles,
        "下一轮剩余": format_duration(view.next_cycle_seconds),
        "有地形选项": bool(view.facility.terrain_options),
        "已选地形": terrain if plain_text else markdown_literal(terrain),
        "地形数量": len(view.facility.terrain_options),
        "积存上限": view.facility.catch_up_limit,
    }


def terrain_command(view: SectProductionView, pool: str) -> str:
    return f"{view.facility.kind} 选地形 {pool}" if view.started and view.can_collect else ""


def terrain_values(view: SectProductionView) -> dict[str, object]:
    return {
        **viewed_values(view),
        "地形列表": [
            {
                "名称": markdown_literal(_terrain_name(pool)),
                "地形参数": pool if view.started and view.can_collect else "",
            }
            for pool in view.facility.terrain_options
        ],
        "可清地形": bool(view.started and view.can_collect and view.terrain),
    }


def settlement_values(result: SectProductionResult) -> dict[str, object]:
    view = result.view
    return {
        **viewed_values(view),
        "结算轮数": result.settled_cycles,
        "灵石": result.spirit_stones,
        "宗主灵石": result.spirit_stones_after,
        "产出列表": [
            {
                "序号": index,
                "品级": markdown_literal(item.grade_name),
                "名称": markdown_literal(item.name),
                "物品引用": item_reference(item.content_id, item.grade_id),
                "数量": item.quantity,
            }
            for index, item in enumerate(result.outputs, start=1)
        ],
        "无产出": not result.outputs and not result.spirit_stones,
    }


__all__ = ["settlement_values", "terrain_command", "terrain_values", "viewed_values"]
