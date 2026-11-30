"""道侣名册的 Markdown 字段与动作投影。"""

from __future__ import annotations

from decimal import Decimal

from message import SendAction
from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.daolv_jiejiao import (
    CompanionConversation,
    CompanionFailure,
    CompanionUnknownFailure,
    CompanionFarewellResult,
    CompanionGiftResult,
    CompanionInvitationResult,
    CompanionRosterView,
)

from ...presentation import item_reference


def roster_values(views: tuple[CompanionRosterView, ...]) -> dict[str, object]:
    """投影道侣名册事实，固定标题、空态和查看提示交给 Markdown。"""

    return {
        "道侣列表": [
            {
                "序号": index,
                "名称": markdown_literal(view.definition.name),
                "查看目标": view.definition.companion_id,
                "境界": markdown_literal(view.realm_name),
                "等级": view.level,
                "地点": markdown_literal(view.definition.location_name),
                "同行": view.is_active,
            }
            for index, view in enumerate(views, start=1)
        ],
    }


def roster_actions(views: tuple[CompanionRosterView, ...]) -> tuple[SendAction, ...]:
    return tuple(
        SendAction(
            f"companion.view.{view.definition.companion_id}",
            view.definition.name,
            f"查看 {view.definition.companion_id}",
            behavior="callback",
            style="secondary",
        )
        for view in views
    )


def conversation_values(result: CompanionConversation) -> dict[str, object]:
    definition = result.view.definition
    return {
        "名称": markdown_literal(definition.name),
        "对话": markdown_literal(result.line),
        "偏好": markdown_literal(definition.dialogue.preference),
    }


def _affection_number(value: Decimal) -> str:
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def gift_values(
    result: CompanionGiftResult, *, invitation_affection: Decimal,
) -> dict[str, object]:
    definition = result.view.definition
    reward = None
    if result.first_full:
        if result.reward_item is None or result.reward_grade is None:
            raise RuntimeError("道侣首次圆满结果缺少回礼")
        reward = {
            "名称": markdown_literal(result.reward_item.name),
            "物品引用": item_reference(result.reward_item.item_id, result.reward_grade.grade_id),
            "数量": result.reward_quantity,
            "圆满对话": markdown_literal(definition.dialogue.full_affection),
        }
    grade = result.grade
    if result.accepted and grade is None:
        raise RuntimeError("已接受的道侣赠礼缺少品级结果")
    activation = result.treasure_activation
    return {
        "名称": markdown_literal(definition.name),
        "物品": markdown_literal(result.item.name),
        "接受": result.accepted,
        "已处理": result.replayed,
        "通用合意话语": result.preference == "合意" and result.dialogue is None,
        "对话": markdown_literal(result.dialogue or ""),
        "品级": markdown_literal(grade.name) if grade is not None else "",
        "品级倍率": grade.ability_multiplier if grade is not None else 0,
        "数量": result.quantity,
        "基础好感": _affection_number(result.base_affection),
        "喜好程度": markdown_literal(result.preference),
        "喜好倍率": _affection_number(result.preference_multiplier),
        "实际好感": _affection_number(result.affection_gain),
        "当前好感": _affection_number(result.affection_after),
        "邀约门槛": _affection_number(invitation_affection),
        "回礼": reward,
        "灵宝": {
            "名称": markdown_literal(activation.name),
            "有加成好感": activation.affection_before is not None,
            "加成前好感": activation.affection_before,
            "加成后好感": activation.affection_after,
            "历史说明": markdown_literal(activation.historical_summary),
        } if activation is not None else None,
    }


def invitation_values(result: CompanionInvitationResult) -> dict[str, object]:
    return {
        "名称": markdown_literal(result.view.definition.name),
        "对话": markdown_literal(result.dialogue),
        "已经同行": result.already_active,
        "首次同行": result.first_invitation,
    }


def farewell_values(result: CompanionFarewellResult) -> dict[str, object]:
    return {
        "名称": markdown_literal(result.definition.name),
        "地点": markdown_literal(result.definition.location_name),
        "对话": markdown_literal(result.dialogue),
    }


def error_values(error: Exception) -> dict[str, object]:
    failure = error if isinstance(error, CompanionFailure) else CompanionUnknownFailure()
    return {"原因": failure.text()}
