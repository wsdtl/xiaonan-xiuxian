from __future__ import annotations

from launch import logger
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.duihuan import DuihuanConflictError, DuihuanError

from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext


@GameCommand.command(
    cmd=("兑换", "兑换码"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "查看与工具",
            "usage": (
                "兑换 XN2026",
                "兑换 <码>",
            ),
            "order": 80,
        
            "text": "每个码每人限次(数据里定);码是 3-32 位大写字母数字,不区分大小写,允许首尾空白"},
    },
)
async def redeem_code(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.duihuan
    raw = " ".join(str(message or "").split())
    try:
        result = await feature.redeem(game_user_id, message_context.request_id, raw)
        await send_player_markdown(
            {
                "名称": markdown_literal(result.name),
                "兑换码": markdown_literal(result.code),
                "发放列表": [
                    {
                        "名称": markdown_literal(grant.name),
                        "灵石": grant.kind == "灵石",
                        "数量": grant.quantity,
                    }
                    for grant in result.grants
                ],
                "旧发放记录": markdown_literal(result.granted),
            },
            exit_key="兑换-成功",
        )
    except (DuihuanError, DuihuanConflictError) as exc:
        from plugins.xiuxian.game.features.duihuan.failures import ExchangeFailure, ExchangeUnknown

        failure = exc if isinstance(exc, ExchangeFailure) else ExchangeUnknown()
        if isinstance(failure, ExchangeUnknown):
            # 兑换码可能出现在底层异常文本中，只记录诊断类型和请求编号。
            cause = exc.__cause__ or exc
            logger.error("兑换失败: 用户 {} 请求 {} 异常 {}", game_user_id, message_context.request_id, type(cause).__name__)
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="兑换-失败",
        )


__all__ = []
