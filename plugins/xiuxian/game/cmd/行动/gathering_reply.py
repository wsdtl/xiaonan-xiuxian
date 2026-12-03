"""采药与采矿共用的模板字段投影。"""

from datetime import datetime

from message.md_templates import markdown_literal
from plugins.xiuxian.game.features._gathering import (
    GatheredItem,
    GatheringFeature,
    GatheringProgress,
    GatheringSettlement,
    GatheringStarted,
)

from ..presentation import format_duration, item_reference, span_seconds


def _item_values(feature: GatheringFeature, item: GatheredItem) -> dict[str, object]:
    name, grade = feature.item_names(item.item_id, item.grade_id)
    return {
        "名称": markdown_literal(name),
        "品级": markdown_literal(grade),
        "数量": item.quantity,
        "物品引用": item_reference(item.item_id, item.grade_id),
    }


def countdown_values(value: GatheringStarted) -> dict[str, object]:
    return {
        "玩法": value.kind,
        "秒": value.active_seconds,
        "触发保底": value.pity_triggered,
        "距保底次数": value.pity_remaining,
    }


def started_values(value: GatheringStarted, ends_at: datetime) -> dict[str, object]:
    return {
        "玩法": value.kind,
        "地点": markdown_literal(value.place_name),
        "地形": markdown_literal(value.terrain),
        "参与用户": value.participant_count,
        "同行道侣": value.companion_count,
        "采集单位": value.gathering_unit_count,
        "预计用时": format_duration(span_seconds(value.started_at, ends_at)),
    }


def progress_values(
    feature: GatheringFeature, value: GatheringProgress, *, hosting: bool,
) -> dict[str, object]:
    remaining = value.remaining_seconds
    if not hosting:
        remaining = feature.active_remaining_seconds(remaining)
    return {
        "玩法": value.kind,
        "采矿": value.kind == "采矿",
        "地点": markdown_literal(value.place_name),
        "地形": markdown_literal(value.terrain),
        "参与用户": value.participant_count,
        "同行道侣": value.companion_count,
        "劳动力": value.labor_count,
        "剩余时间": format_duration(remaining),
        "累计数量": value.group_quantity,
        "已结束": value.settled,
        "由托管结束": hosting and not value.settled,
        "可结束": not hosting and value.can_end and not value.settled,
        "等待结束": not (hosting or value.can_end or value.settled),
        "物品": [_item_values(feature, item) for item in value.own_items],
    }


def settlement_values(feature: GatheringFeature, value: GatheringSettlement) -> dict[str, object]:
    detail = None
    roster = []
    if len(value.users) == 1:
        user = value.users[0]
        activation = user.treasure_activation
        ratio = user.treasure_ratio
        detail = {
            "名称": markdown_literal(user.character_name),
            "查看目标": user.game_user_id,
            "采集数量": sum(item.quantity for item in user.items),
            "采矿": value.kind == "采矿",
            "物品": [_item_values(feature, item) for item in user.items],
            "道侣详情": {
                "名称": markdown_literal(user.assisting_companion_name),
                "查看目标": user.assisting_companion_id if user.assisting_companion_id else "",
            } if user.assisting_companion_name else None,
            "灵宝": {
                "名称": markdown_literal(activation.name),
                "历史说明": markdown_literal(activation.summary) if ratio is None else "",
                "收获增幅": {
                    "百分比": round(ratio * 100),
                    "最低增加量": user.minimum_treasure_bonus,
                    "玩法": value.kind,
                } if ratio is not None and ratio > 0 else None,
                "查看目标": activation.treasure_id,
            } if activation is not None else None,
        }
    elif len(value.users) <= 3:
        roster = [
            {
                "名称": markdown_literal(user.character_name),
                "道侣名称": markdown_literal(user.assisting_companion_name),
                "采集数量": sum(item.quantity for item in user.items),
            }
            for user in value.users
        ]
    return {
        "玩法": value.kind,
        "采矿": value.kind == "采矿",
        "地点": markdown_literal(value.place_name),
        "地形": markdown_literal(value.terrain),
        "参与用户": value.participant_count,
        "同行道侣": value.companion_count,
        "结算次数": value.settlement_count,
        "物品总数": value.total_quantity,
        "人物详情": detail,
        "队伍名单": roster,
    }
