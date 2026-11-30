"""查看类命令入口。"""

from __future__ import annotations


from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.features.chakan_juese import CharacterOverviewError
from plugins.xiuxian.game.features.chakan_wupin import ItemGradeQueryError, ItemInspectionResult

from ...actions import position_actions
from ...command import GameCommand
from ...companion_page import send_companion_page
from . import md_reply
from .site import router
from ..角色.md_reply import overview_values
from ...message_dispatch import send_player_markdown


@GameCommand.command(
    cmd="查看",
    metadata={
        "scope": "通用",
        "guard_rule": "始终可用",
        "help": {
            "category": "查看与工具",
            "usage": ("查看 清心散", "查看 编号", "查看 名称"),
            "order": 12,

            "text": "只读查询,不改变人物, 背包或世界状态"},
    },
)
async def inspect_entity(game_user_id: str, message: str) -> None:
    query = " ".join(str(message or "").split())
    if not query:
        await send_player_markdown({}, exit_key="查看-缺参数")
        return

    features = current_game_services().features
    chakan = features.chakan_juese
    own_name = await chakan.own_name(game_user_id)
    if own_name and query in (own_name, game_user_id):
        try:
            overview = await chakan.inspect(game_user_id)
        except LocationMissingError:
            await send_player_markdown({}, exit_key="存档-位置缺失")
            return
        except CharacterOverviewError:
            from plugins.xiuxian.game.features.chakan_juese.failures import ViewUnavailable
            await send_player_markdown({"原因": ViewUnavailable().text()}, exit_key="查看-失败")
            return
        race = features.zhongzu.find(overview.character.race)
        await send_player_markdown(
            overview_values(
                overview, features.weizhi.character_panel(), race_number=race.number if race else "", lookup=True,
            ),
            exit_key="人物",
        )
        return

    # 敌人使用正式敌人池的名称和编号。
    if query in features.chakan_wupin.enemy_identifiers():
        feature = features.chakan_wupin
        detail = feature.inspect_enemy(query)
        if detail is None:
            await send_player_markdown({"查询": markdown_literal(query)}, exit_key="查看-未找到")
            return
        result = ItemInspectionResult(
            query, detail=detail, related_details=feature.related_details(detail),
        )
        await _send_definition(result)
        return
    # 按编号或姓名优先查看已结交的道侣实例。
    weizhi = features.weizhi
    if await send_companion_page(game_user_id, query):
        return

    try:
        result = await features.chakan_wupin.inspect(query, game_user_id)
    except ItemGradeQueryError as exc:
        await send_player_markdown(md_reply.invalid_grade_values(exc), exit_key="查看-品级无效")
        return
    detail = result.detail
    if detail is not None and detail.section == "道侣":
        if await send_companion_page(game_user_id, detail.item_id):
            return
    if detail is None:
        try:
            person = await weizhi.inspect_cultivator(game_user_id, query)
        except LocationMissingError:
            await send_player_markdown({}, exit_key="存档-位置缺失")
            return
        if person is not None:
            await send_player_markdown(
                {
                    "姓名": markdown_literal(person.name),
                    "查看目标": person.game_user_id,
                    "境界": markdown_literal(person.realm_name),
                    "等级": person.level,
                    "性别": markdown_literal(person.gender),
                    "位置动作": position_actions(weizhi.nearby_cultivator_actions()),
                },
                exit_key="查看-修士",
                use_exit_fallback=True,
            )
            return
    if result.candidates:
        await _send_candidates(result)
    elif detail is None:
        await send_player_markdown(
            {"查询": markdown_literal(result.query)},
            exit_key="查看-未找到",
        )
    else:
        await _send_definition(result)


async def _send_candidates(result: ItemInspectionResult) -> None:
    await send_player_markdown(
        {
            "查询": markdown_literal(result.query),
            "候选列表": [
                {
                    "序号": index,
                    "分类": markdown_literal(candidate.section),
                    "名称": markdown_literal(candidate.name),
                    "编号": markdown_literal(candidate.item_id),
                    "查看目标": candidate.item_id,
                }
                for index, candidate in enumerate(result.candidates, start=1)
            ],
        },
        exit_key="查看-候选",
    )


async def _send_definition(result: ItemInspectionResult) -> None:
    if result.detail is None:
        raise ValueError("查看定义缺少实体")
    await send_player_markdown(
        md_reply.definition_values(result),
        exit_key="查看-定义",
        actions=(md_reply.baike_action(result.detail.item_id),),
        use_exit_fallback=result.detail.section not in md_reply.NAVIGABLE_DEFINITION_SECTIONS,
    )


__all__ = ["router"]
