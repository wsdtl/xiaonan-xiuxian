"""探险回执的业务字段投影。"""

from collections import Counter

from plugins.xiuxian.game.web.pages import battle_report_url
from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.character_panel import ResourcePanel
from plugins.xiuxian.game.features.tanxian import (
    ExplorationFeature,
    ExplorationFeatureError,
    ExplorationProgress,
    ExplorationSettlement,
    ExplorationStarted,
)

from ...character_overview import resource_values
from ...presentation import (
    format_duration,
    item_reference,
    recovery_bonus_values,
    span_seconds,
)


def failure_values(error: ExplorationFeatureError) -> dict[str, object]:
    from plugins.xiuxian.game.features.tanxian import ExplorationFailure, ExplorationUnknown

    failure = error if isinstance(error, ExplorationFailure) else ExplorationUnknown()
    return {"原因": failure.text()}


def started_values(value: ExplorationStarted) -> dict[str, object]:
    return {
        "地点": markdown_literal(value.location_name),
        "参与用户": value.participant_count,
        "同行道侣": value.companion_count,
        "预计场数": value.battle_count,
        "预计用时": format_duration(span_seconds(value.started_at, value.ends_at)),
    }


def progress_values(value: ExplorationProgress, *, hosting: bool) -> dict[str, object]:
    return {
        "地点": markdown_literal(value.location_name),
        "场数": value.unlocked_battles,
        "总场数": value.total_battles,
        "剩余场数": value.remaining_battles,
        "剩余时间": format_duration(value.remaining_seconds),
        "存活用户": value.surviving_users,
        "存活道侣": value.surviving_companions,
        "杀敌": value.defeated_enemies,
        "灵石": value.spirit_stones,
        "物品数量": value.item_quantity,
        "已结束": value.ended,
        "由托管结束": hosting,
        "可结算": value.can_settle and not hosting,
    }


def settlement_values(
    feature: ExplorationFeature, value: ExplorationSettlement, resources: ResourcePanel,
) -> dict[str, object]:
    consumed: Counter[tuple[str, str]] = Counter()
    drops: Counter[tuple[str, str]] = Counter()
    for user in value.users:
        for item_id, grade_id, quantity in user.consumed:
            consumed[item_id, grade_id] += quantity
        for item_id, grade_id, quantity in user.drops:
            drops[item_id, grade_id] += quantity
    users = len(value.users)
    characters = []
    roster = []
    treasure = None
    if users == 1:
        user = value.users[0]
        activation = user.treasure_activation
        if activation is not None:
            treasure = {
                "名称": markdown_literal(activation.name),
                "物品名称": markdown_literal(activation.item_name),
                "原品级": markdown_literal(activation.item_grade),
                "升后品级": markdown_literal(activation.upgraded_grade),
                "额外数量": activation.extra_quantity,
                "恢复增幅": recovery_bonus_values(activation.recovery_ratio),
                "历史说明": markdown_literal(activation.historical_summary),
                "查看目标": activation.treasure_id,
            }
        for character in user.characters:
            amounts = {"血气": character.health, "精神": character.spirit, "神魂": character.soul}
            caps = {"血气上限": character.health_max, "精神上限": character.spirit_max, "神魂上限": character.soul_max}
            characters.append({
                "名称": markdown_literal(character.name) if len(user.characters) > 1 else "",
                "道侣": character.companion,
                "存活": character.alive,
                "武器经验": character.weapon_experience,
                "资源": resource_values(amounts, caps, resources),
                "伤势": [
                    {
                        "名称": markdown_literal(injury.name),
                        "层数": injury.stacks,
                        "查看目标": injury.injury_id,
                    }
                    for injury in character.injuries
                ],
            })

    def item_row(item_id: str, grade_id: str, quantity: int) -> dict[str, object]:
        name, grade = feature.item_names(item_id, grade_id)
        return {
            "名称": markdown_literal(name),
            "品级": markdown_literal(grade),
            "物品引用": item_reference(item_id, grade_id),
            "数量": quantity,
        }

    def items(values: Counter[tuple[str, str]]) -> list[dict[str, object]]:
        return [
            item_row(item_id, grade_id, quantity)
            for (item_id, grade_id), quantity in sorted(values.items())
        ]

    def card_results(rows: tuple[tuple[str, str, str], ...]) -> list[dict[str, object]]:
        counts = Counter(rows)
        return [
            {**item_row(item_id, grade_id, quantity), "结果": outcome}
            for (item_id, grade_id, outcome), quantity in sorted(counts.items())
        ]

    if users > 1:
        for user in value.users:
            personal_drops = Counter({(item, grade): quantity for item, grade, quantity in user.drops})
            for item_id, grade_id, _ in user.card_acquisitions:
                personal_drops.pop((item_id, grade_id), None)
            roster.append({
                "名称": markdown_literal(user.character_name),
                "灵石": user.spirit_stones,
                "角色": [
                    {"名称": markdown_literal(character.name), "存活": character.alive,
                     "武器经验": character.weapon_experience}
                    for character in user.characters
                ],
                "物品": items(personal_drops),
                "构筑取得": card_results(user.card_acquisitions),
            })
    elif users == 1:
        for item_id, grade_id, _ in value.users[0].card_acquisitions:
            drops.pop((item_id, grade_id), None)

    return {
        "地点": markdown_literal(value.location_name),
        "场数": value.battle_count,
        "剩余场数": value.remaining_battles,
        "参与用户": value.participant_count,
        "同行道侣": value.companion_count,
        "杀敌": value.defeated_enemies,
        "灵石": value.total_spirit_stones,
        "物品数量": value.total_item_quantity,
        "提前结束": value.early,
        "零场提前结束": value.early and not value.battle_count,
        "有人存活": any(character.alive for user in value.users for character in user.characters),
        "灵宝": treasure,
        "人物详情": characters,
        "队伍名单": roster,
        "队伍消耗": items(consumed),
        "物品掉落": items(drops) if users == 1 else [],
        "个人构筑取得": card_results(value.users[0].card_acquisitions) if users == 1 else [],
        "所得武器": [
            {
                "人物": markdown_literal(user.character_name),
                "名称": markdown_literal(feature.weapon_name(item_id)),
                "查看目标": item_id,
                "器阶": markdown_literal(stage),
                "等级": level,
            }
            for user in value.users
            for item_id, stage, level in user.weapons
        ],
        "战报列表": [
            {"场次": index, "战报链接": battle_report_url(report)}
            for index, report in enumerate(value.battle_report_ids, start=1)
        ],
    }
