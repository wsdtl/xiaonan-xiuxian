"""玩家通用赠送命令。"""

from __future__ import annotations


from launch import logger
from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.presentation import ItemRef, format_item_ref
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.zengsong import GiftFailure, GiftUnknown

from ...presentation import item_reference
from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext


@GameCommand.command(
    cmd="赠送",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "关系",
            "usage": (
                "赠送 云中鹤 灵石 100",
                "赠送 玩家 灵石 数量",
                "赠送 玩家 01200063 3",
                "赠送 玩家 <品级><物品> 数量",
            ),
            "order": 83,
        
            "text": "一次扣清, 一次到账,不留下半途状态;单次数量上限 100000000"},
    },
)
async def send(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.zengsong
    try:
        entry = await feature.enter(game_user_id, message_context.request_id, message)
        values = {
            "接收者": markdown_literal(entry.target_name),
            "接收者编号": entry.target_user_id,
        }
        if entry.kind == "grades":
            await send_player_markdown(
                {
                    **values,
                    "名称": markdown_literal(entry.item_name),
                    "数量": entry.quantity,
                    "品级列表": [
                        {
                            "品级": markdown_literal(grade),
                            "物品引用": item_reference(entry.item_id, grade_id),
                        }
                        for grade, grade_id in entry.grades
                    ],
                },
                exit_key="赠送-选品级",
            )
        elif entry.kind == "stones" and entry.result is not None:
            await send_player_markdown(
                {**values, "数量": entry.result.quantity},
                exit_key="赠送-灵石",
            )
        elif entry.kind == "item" and entry.result is not None:
            result = entry.result
            await send_player_markdown(
                {
                    **values,
                    "名称": markdown_literal(result.item_name),
                    "品级": markdown_literal(result.grade_name),
                    "数量": result.quantity,
                    "物品引用": item_reference(result.item_id, result.grade_id),
                },
                exit_key="赠送-物品",
            )
        else:
            raise RuntimeError(f"无法识别的赠送结果: {entry.kind}")
    except GiftFailure as exc:
        if isinstance(exc, GiftUnknown):
            logger.exception("赠送失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
        await send_player_markdown(
            {"原因": exc.text()},
            exit_key="赠送-失败",
        )
