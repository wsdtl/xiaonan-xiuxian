"""人物突破命令。"""

from __future__ import annotations

from launch import logger
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.renwu_peiyang import (
    CharacterBreakthroughRequest,
    CharacterCultivationConflictError,
    CharacterCultivationFeatureError,
)

from ...command import GameCommand
from plugins.xiuxian.game.features.breakthrough_failures import BreakthroughFailure
from ...breakthrough_reply import send_rejection, success_values
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext
from collections.abc import Mapping

from message.md_templates import markdown_literal


_WEAPON_REJECTIONS = (
    "缺少武器", "武器无唯一匹配", "目标不存在", "赠送自己",
    "保留武器", "状态限制", "状态变化", "请求冲突",
)


async def _send_weapon_failure(
    exit_key: str,
    error: CharacterCultivationFeatureError | CharacterCultivationConflictError,
    context: MessageContext,
) -> None:
    from plugins.xiuxian.game.features.renwu_peiyang import WeaponFailure, WeaponUnknown

    failure = error if isinstance(error, WeaponFailure) else WeaponUnknown()
    if isinstance(failure, WeaponUnknown):
        logger.exception("武器操作失败: 用户 {} 请求 {}", context.game_user_id, context.request_id)
    await send_player_markdown(
        {"原因": failure.text()},
        exit_key=exit_key,
    )


@GameCommand.command(
    cmd=("突破", "人物突破"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "usage": (
                "突破",
                "突破 聚血丹",
                "突破 丹药编号或名称",
            ),
            "order": 32,

            "text": "不指定丹药不消耗物品;指定时消耗纳戒中最低品级的一枚对应突破丹并获得永久属性;须当前境界已满级且该境界还没突破过"},
    },
)
async def breakthrough_character(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.renwu_peiyang
    try:
        result = await feature.breakthrough(
            CharacterBreakthroughRequest(
                game_user_id, message_context.request_id, message.strip()
            )
        )
        await send_player_markdown(
            success_values(result),
            exit_key="突破-成功",
        )
    except (BreakthroughFailure, CharacterCultivationFeatureError, CharacterCultivationConflictError) as exc:
        try:
            offer = await feature.breakthrough_offer(game_user_id)
        except (BreakthroughFailure, CharacterCultivationFeatureError, CharacterCultivationConflictError):
            offer = None
        await send_rejection("突破", exc, game_user_id, message_context.request_id, offer)


@GameCommand.command(
    cmd=("装备武器", "切换武器"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "usage": ("装备武器", "装备武器 武器uid或编号"),
            "order": 33,

            "text": "只切换武器实例,不改变等级, 器阶与器律"},
    },
)
async def equip_weapon(
    game_user_id: str,
    message: str,
    message_context: MessageContext,
) -> None:
    feature = current_game_services().features.renwu_peiyang
    try:
        token = message.strip()
        if not token:
            instances, equipped = await feature.weapon_inventory(game_user_id)
            await send_player_markdown(
                {"武器列表": [_weapon_values(row, equipped) for row in instances]},
                exit_key="装备武器-页面",
            )
            return
        chosen = await feature.equip_weapon(game_user_id, message_context.request_id, token)
        await send_player_markdown(
            _weapon_values(chosen),
            exit_key="装备武器-成功",
        )
    except (BreakthroughFailure, CharacterCultivationFeatureError, CharacterCultivationConflictError) as exc:
        await _send_weapon_failure("装备武器-失败", exc, message_context)


def _weapon_values(row: Mapping[str, object], equipped: str = "") -> dict[str, object]:
    name = str(row.get("名称") or "")
    content_id = str(row.get("编号") or "")
    uid = str(row.get("唯一编号") or "")
    current = bool(uid and uid == equipped)
    view = f"查看 {content_id}" if content_id else ""
    equip = f"装备武器 {uid}" if uid and not current else ""
    return {
        "名称": markdown_literal(name),
        "编号": markdown_literal(content_id),
        "器阶": markdown_literal(str(row.get("器阶") or "")),
        "等级": row.get("等级"),
        "已装备": current,
        "武器命令": f"{view}|{equip}" if view and equip else view or equip,
        "武器有分支": bool(view and equip),
    }


@GameCommand.command(
    cmd=("赠送武器", "转赠武器"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "usage": ("赠送武器 目标姓名 武器uid或编号",),
            "order": 34,

            "text": "武器等级, 器阶, 器律一起转移;当前装备被转走时自动换下一把"},
    },
)
async def gift_weapon(
    game_user_id: str,
    message: str,
    message_context: MessageContext,
) -> None:
    feature = current_game_services().features.renwu_peiyang
    parts = message.strip().split(None, 1)
    if len(parts) != 2:
        await send_player_markdown({}, exit_key="赠送武器-格式错误")
        return
    try:
        result = await feature.gift_weapon(
            game_user_id, message_context.request_id, parts[0], parts[1]
        )
        await send_player_markdown(
            {
                "名称": markdown_literal(result.weapon_name),
                "编号": markdown_literal(result.content_id),
                "目标名称": markdown_literal(result.target_name),
            },
            exit_key="赠送武器-成功",
        )
    except (BreakthroughFailure, CharacterCultivationFeatureError, CharacterCultivationConflictError) as exc:
        await _send_weapon_failure("赠送武器-失败", exc, message_context)


__all__ = []
