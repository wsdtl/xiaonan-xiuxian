"""人物突破命令。"""

from __future__ import annotations

from game.app import current_game_services
from game.core.character import CharacterStateError
from game.core.database import StateAddress, StateConflictError, TransactionCommand
from game.features.renwu_peiyang import (
    CharacterBreakthroughRequest,
    CharacterCultivationConflictError,
    CharacterCultivationFeatureError,
)

from ...command import GameCommand
from . import reply
from ...reply_composer import send_game_reply
from launch.adapter import MessageContext
from message import M
from typing import Any


@GameCommand.command(
    cmd=("突破", "人物突破"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "summary": "消耗对应突破丹为人物突破境界",
            "usage": (
                "突破 小还丹",
                "突破 丹药编号或名称",
            ),
            "side_effect": "消耗纳戒中最低品级的一枚对应突破丹；须当前境界已满级且该境界还没突破过",
            "order": 32,
        },
    },
)
async def breakthrough_character(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    feature = current_game_services().features.renwu_peiyang
    try:
        result = await feature.breakthrough(
            CharacterBreakthroughRequest(
                game_user_id, message_context.request_id, message.strip()
            )
        )
        await send_game_reply(
            reply.breakthrough(feature, result),
            title=f"突破 {result .medicine_name }",
        )
    except (CharacterCultivationFeatureError, CharacterCultivationConflictError) as exc:
        # 名字写错时别让人猜：把本境界的候选丹一并端出来（算不出来就照旧只报错）。
        try:
            offer = await feature.breakthrough_offer(game_user_id)
        except (CharacterCultivationFeatureError, CharacterCultivationConflictError):
            offer = None
        await send_game_reply(
            reply.error(feature, str(exc), feature.format_actions(), offer),
            title="突破",
        )


@GameCommand.command(
    cmd=("装备武器", "切换武器"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "summary": "查看自己持有的武器并切换当前装备",
            "usage": ("装备武器", "装备武器 武器uid或编号"),
            "side_effect": "只切换武器实例，不改变等级、器阶与器律",
            "order": 33,
        },
    },
)
async def equip_weapon(
    game_user_id: str,
    message: str,
    message_context: MessageContext,
    manager: Any,
) -> None:
    services = current_game_services()
    character = services.core.character
    try:
        instances = await character.weapon_instances(game_user_id)
        snapshot = await services.core.database.get(
            StateAddress(game_user_id, "weapon", "main")
        )
        equipped = "" if snapshot is None else str(snapshot.value.get("装备") or "")
        token = message.strip()
        if not token:
            builder = M.document().section("武器", icon="game.dagger")
            for row in instances:
                name = str(row.get("名称") or "")
                content_id = str(row.get("编号") or "")
                uid = str(row.get("唯一编号") or "")
                mark = " 当前" if uid == equipped else ""
                builder.line(
                    f"{name }（{content_id }） {row .get ('器阶')} "
                    f"等级{row .get ('等级')}{mark } ",
                    M.command("查看", f"查看武器 {uid }"),
                )
            if not instances:
                builder.line("没有武器实例。")
            await send_game_reply(builder, title="武器")
            return
        matches = [
            row
            for row in instances
            if token
            in {
                str(row.get("唯一编号") or ""),
                str(row.get("编号") or ""),
                str(row.get("名称") or ""),
            }
        ]
        if len(matches) != 1:
            raise CharacterStateError(f"没有唯一匹配的武器：{token }")
        chosen = matches[0]
        uid = str(chosen.get("唯一编号") or "")
        mutation = await character.plan_weapon_equip(game_user_id, weapon_uid=uid)
        await services.core.database.commit(
            TransactionCommand(
                game_user_id,
                message_context.request_id,
                "装备武器",
                (mutation,),
                {"武器": uid, "编号": chosen.get("编号")},
            )
        )
        builder = M.document().section("武器", icon="game.dagger")
        builder.line(
            M.status("已装备", tone="positive"),
            f"{chosen .get ('名称')}（{chosen .get ('编号')}）",
        )
        await send_game_reply(builder, title="装备武器")
    except (CharacterStateError, StateConflictError) as exc:
        builder = M.document().section("武器", icon="game.dagger")
        builder.line(M.status("无法装备", tone="negative"), str(exc))
        await send_game_reply(builder, title="装备武器")


async def view_weapon(
    game_user_id: str,
    message: str,
    message_context: MessageContext,
    manager: Any,
) -> None:
    services = current_game_services()
    character = services.core.character
    instances = await character.weapon_instances(game_user_id)
    token = message.strip()
    if token:
        matches = [
            row
            for row in instances
            if token
            in {
                str(row.get("唯一编号") or ""),
                str(row.get("编号") or ""),
                str(row.get("名称") or ""),
            }
        ]
    else:
        snapshot = await services.core.database.get(
            StateAddress(game_user_id, "weapon", "main")
        )
        equipped = "" if snapshot is None else str(snapshot.value.get("装备") or "")
        matches = [
            row
            for row in instances
            if str(row.get("唯一编号") or "") == equipped
        ]
        if not matches and instances:
            matches = [instances[0]]
    builder = M.document().section("武器", icon="game.dagger")
    if len(matches) != 1:
        builder.line(
            M.status("无法查看", tone="negative"),
            "没有唯一匹配的武器。" if token else "还没有武器。",
        )
        await send_game_reply(builder, title="武器")
        return
    chosen = matches[0]
    entity = services.core.data.entity("武器", str(chosen.get("编号") or ""))
    from game.core.item_catalog.weapon_text import weapon_card

    for value in weapon_card(entity):
        builder.line(value)
    uid = str(chosen.get("唯一编号") or "")
    builder.line(M.command("装备这把武器", f"装备武器 {uid}"))
    await send_game_reply(builder, title="武器")


@GameCommand.command(
    cmd=("赠送武器", "转赠武器"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "summary": "把自己的一把武器实例整把转给另一名玩家",
            "usage": ("赠送武器 目标姓名 武器uid或编号",),
            "side_effect": "武器等级、器阶、器律一起转移；当前装备被转走时自动换下一把",
            "order": 34,
        },
    },
)
async def gift_weapon(
    game_user_id: str,
    message: str,
    message_context: MessageContext,
    manager: Any,
) -> None:
    services = current_game_services()
    character = services.core.character
    parts = message.strip().split(None, 1)
    try:
        if len(parts) != 2:
            raise CharacterStateError("写法：赠送武器 目标姓名 武器uid或编号")
        target_name, token = parts
        target_game_user_id = await character.find_by_name(target_name)
        if target_game_user_id is None:
            raise CharacterStateError(f"找不到玩家：{target_name }")
        instances = await character.weapon_instances(game_user_id)
        matches = [
            row
            for row in instances
            if token
            in {
                str(row.get("唯一编号") or ""),
                str(row.get("编号") or ""),
                str(row.get("名称") or ""),
            }
        ]
        if len(matches) != 1:
            raise CharacterStateError(f"没有唯一匹配的武器：{token }")
        chosen = matches[0]
        uid = str(chosen.get("唯一编号") or "")
        left, right = await character.plan_weapon_transfer(
            game_user_id, target_game_user_id, weapon_uid=uid
        )
        await services.core.database.commit(
            TransactionCommand(
                game_user_id,
                message_context.request_id,
                "赠送武器",
                (left, right),
                {"目标": target_game_user_id, "武器": uid, "编号": chosen.get("编号")},
            )
        )
        builder = M.document().section("武器", icon="game.dagger")
        builder.line(
            M.status("已转赠", tone="positive"),
            f"{chosen .get ('名称')}（{chosen .get ('编号')}） → {target_name }",
        )
        await send_game_reply(builder, title="赠送武器")
    except (CharacterStateError, StateConflictError) as exc:
        builder = M.document().section("武器", icon="game.dagger")
        builder.line(M.status("无法转赠", tone="negative"), str(exc))
        await send_game_reply(builder, title="赠送武器")


__all__ = []
