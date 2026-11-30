"""闭关回执的业务字段投影。"""

from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.biguan import (
    RetreatFeature,
    RetreatInsight,
    RetreatProgress,
    RetreatSettlement,
    RetreatStarted,
)
from plugins.xiuxian.game.features.character_panel import ResourcePanel

from ...character_overview import resource_values
from ...presentation import (
    format_duration,
    span_seconds,
    item_reference,
)


def _insight_values(feature: RetreatFeature, insight: RetreatInsight) -> dict[str, object]:
    name, grade = feature.cultivation_names(insight.content_id, insight.grade_id, insight.category)
    return {"轮次": insight.round_number, "名称": markdown_literal(name), "品级": markdown_literal(grade)}


def started_values(value: RetreatStarted, *, hosting: bool) -> dict[str, object]:
    return {
        "地点": markdown_literal(value.location_name),
        "参与用户": value.participant_count,
        "同行道侣": value.companion_count,
        "角色数量": value.character_count or value.participant_count + value.companion_count,
        "由托管结束": hosting,
        "预计用时": format_duration(
            span_seconds(value.started_at, value.maximum_ends_at) if hosting else value.active_seconds
        ),
    }


def progress_values(
    feature: RetreatFeature, value: RetreatProgress, *, hosting: bool,
) -> dict[str, object]:
    remaining = value.remaining_seconds
    if not hosting:
        remaining = feature.active_remaining_seconds(remaining)
    return {
        "地点": markdown_literal(value.location_name),
        "参与用户": value.participant_count,
        "同行道侣": value.companion_count,
        "角色数量": value.participant_count + value.companion_count,
        "闭关单位": 1 if hosting else feature.active_rounds(),
        "剩余时间": format_duration(remaining),
        "已出关": value.settled,
        "由托管结束": hosting and not value.settled,
        "可以出关": value.can_end and not (hosting or value.settled),
        "等待出关": not (value.can_end or value.settled),
        "全体感悟": value.group_insight_count,
        "感悟": [_insight_values(feature, insight) for insight in value.own_insights],
    }


def settlement_values(
    feature: RetreatFeature, value: RetreatSettlement, resources: ResourcePanel,
) -> dict[str, object]:
    character_count = sum(len(user.characters) for user in value.users)
    insight_count = sum(len(user.insights) for user in value.users)
    details = []
    roster = []
    insights = []
    treasure = None

    if len(value.users) == 1:
        user = value.users[0]
        activation = user.treasure_activation
        if activation is not None:
            treasure = {
                "名称": markdown_literal(activation.name),
                "额外感悟次数": activation.extra_insights,
                "经验变化": activation.experience_before is not None,
                "原每轮经验": activation.experience_before,
                "现每轮经验": activation.experience_after,
                "疗养进度倍率": activation.treatment_multiplier,
                "历史说明": markdown_literal(activation.historical_summary),
                "查看目标": activation.treasure_id,
            }
        for character in user.characters:
            amounts = {"血气": character.health, "神魂": character.soul, "精神": character.spirit}
            caps = {
                "血气上限": character.health_max,
                "神魂上限": character.soul_max,
                "精神上限": character.spirit_max,
            }
            details.append({
                "名称": markdown_literal(character.name) if character_count > 1 else "",
                "道侣": character.companion,
                "等级": character.level_after,
                "原等级": character.level_before if character.level_before != character.level_after else None,
                "修为": character.experience_gained,
                "资源": resource_values(amounts, caps, resources),
                "疗伤": [
                    {
                        "名称": markdown_literal(change.name),
                        "原层数": change.before_stacks,
                        "层数": change.after_stacks,
                        "查看目标": change.injury_id,
                    }
                    for change in character.injury_changes
                ],
                "伤势": [
                    {
                        "名称": markdown_literal(injury.name),
                        "层数": injury.stacks,
                        "查看目标": injury.injury_id,
                    }
                    for injury in character.injuries
                ],
                "显示感悟数": not character.companion and 1 < character_count <= 4,
                "没有感悟": not character.companion and not insight_count and not 1 < character_count <= 4,
                "感悟数量": insight_count,
            })
        insights = [
            {
                **_insight_values(feature, insight),
                "新得": insight.outcome == "新得",
                "物品引用": item_reference(insight.content_id, insight.grade_id),
            }
            for insight in user.insights
        ]
    elif 2 <= len(value.users) <= 3:
        for user in value.users:
            if not user.characters:
                continue
            main = next((item for item in user.characters if not item.companion), user.characters[0])
            companion = next((item.name for item in user.characters if item.companion), "")
            roster.append({
                "名称": markdown_literal(main.name),
                "道侣名称": markdown_literal(companion),
                "等级": main.level_after,
                "原等级": main.level_before if main.level_before != main.level_after else None,
                "修为": sum(item.experience_gained for item in user.characters),
            })
    return {
        "地点": markdown_literal(value.location_name),
        "参与用户": value.participant_count,
        "同行道侣": value.companion_count,
        "角色数量": character_count,
        "人物详情": details,
        "队伍名单": roster,
        "灵宝": treasure,
        "感悟": insights,
        "有感悟": bool(insights),
        "伤势层数": sum(
            injury.stacks for user in value.users for character in user.characters
            for injury in character.injuries
        ),
        "总修为": sum(item.experience_gained for user in value.users for item in user.characters),
        "总感悟": insight_count,
    }
