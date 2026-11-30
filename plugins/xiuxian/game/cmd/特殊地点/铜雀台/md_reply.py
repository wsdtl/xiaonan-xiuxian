"""铜雀台预览与结算的 Markdown 字段。"""

from __future__ import annotations


from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.tongquetai import TongquetaiFeature, TongquetaiPreview, TongquetaiSettlement
from plugins.xiuxian.game.features.tongquetai.contracts import SeveredTreasure
from message import SendAction


def _treasure_values(activation: SeveredTreasure | None) -> dict[str, object] | None:
    if activation is None:
        return None
    return {
        "名称": markdown_literal(activation.name),
        "有离契转化率": activation.rate is not None,
        "离契转化率": activation.rate,
        "历史说明": markdown_literal(activation.historical_summary),
    }


def preview_values(value: TongquetaiPreview) -> dict[str, object]:
    """投影夺元预览事实，固定提示与排版交给 Markdown 模板。"""

    protected = value.protected
    severed = value.severed
    return {
        "地点": markdown_literal(value.location_name),
        "道侣": markdown_literal(value.companion_name),
        "等级": value.companion_level,
        "修为": value.cultivation,
        "护契所得": protected.offered,
        "护契承接": protected.accepted,
        "护契溢散": protected.discarded,
        "离契所得": severed.offered,
        "离契承接": severed.accepted,
        "离契溢散": severed.discarded,
        "有护契丹": value.has_medicine,
        "灵宝": _treasure_values(value.treasure_activation),
    }


def preview_actions(
    feature: TongquetaiFeature, value: TongquetaiPreview
) -> tuple[SendAction, ...]:
    """护契只在纳戒有丹时出现。"""

    return tuple(
        SendAction(
            str(button["编号"]),
            str(button["标签"]),
            str(button["命令"]),
            behavior=str(button["行为"]),
            style=str(button["样式"]),
        )
        for button in feature.actions(has_medicine=value.has_medicine)
    )


def settlement_values(value: TongquetaiSettlement) -> dict[str, object]:
    return {
        "地点": markdown_literal(value.location_name),
        "人物": markdown_literal(value.character_name),
        "人物编号": value.game_user_id,
        "道侣": markdown_literal(value.companion_name),
        "道侣编号": value.companion_id,
        "获得修为": value.accepted,
        "溢散修为": value.discarded,
        "重放": value.replayed,
        "护契": {
            "品级": markdown_literal(value.medicine_grade_name),
            "名称": markdown_literal(value.medicine_name),
            "查看目标": value.medicine_id,
        } if value.mode == "护契" else None,
        "离契": value.mode == "离契",
        "故地": markdown_literal(value.companion_origin),
        "灵宝": _treasure_values(value.treasure_activation),
    }
