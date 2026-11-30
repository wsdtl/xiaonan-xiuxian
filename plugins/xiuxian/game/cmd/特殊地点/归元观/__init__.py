from __future__ import annotations

from launch import logger
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.xigen import XigenConflictError, XigenError

from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext


@GameCommand.command(
    cmd="洗根",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "地表",
        "help": {
            "category": "特殊地点",
            "usage": ("洗根",),
            "order": 74,
        
            "text": "消耗一枚灵根重铸丹;修行, 构筑, 种族与道侣关系保持不变"},
    },
)
async def reroll_elements(
    game_user_id: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.xigen
    try:
        result = await feature.change(game_user_id, message_context.request_id)
        await send_player_markdown(
            {
                "姓名": markdown_literal(result.name),
                "丹药": markdown_literal(result.medicine_name),
                "原根性": _elements(result.before),
                "新根性": _elements(result.after),
            },
            exit_key="洗根-成功",
        )
    except (XigenError, XigenConflictError) as exc:
        from plugins.xiuxian.game.features.xigen.failures import WashFailure, WashUnknown

        failure = exc if isinstance(exc, WashFailure) else WashUnknown()
        if isinstance(failure, WashUnknown):
            logger.exception("洗根失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="洗根-失败",
        )


def _elements(value: tuple[tuple[str, float], ...] | str) -> dict[str, object]:
    order = {"木": 0, "火": 1, "土": 2, "金": 3, "水": 4}
    entries = () if isinstance(value, str) else sorted(
        value, key=lambda item: (-item[1], order.get(item[0], len(order))),
    )
    return {
        "旧记录": markdown_literal(value) if isinstance(value, str) else "",
        "根性列表": [
            {"名称": markdown_literal(name), "数值": f"{amount:g}", "有前项": index > 0}
            for index, (name, amount) in enumerate(entries)
        ],
    }


__all__ = []
