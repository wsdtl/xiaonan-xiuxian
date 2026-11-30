from __future__ import annotations

from launch import logger
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.fanben import FanbenConflictError, FanbenError
from plugins.xiuxian.game.features.yixing import YixingConflictError, YixingError

from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from ...presentation import race_values
from launch.adapter import MessageContext


async def _send_failure(
    exit_key: str,
    error: YixingError | FanbenError | YixingConflictError | FanbenConflictError,
    context: MessageContext,
) -> None:
    from plugins.xiuxian.game.features.yixing.failures import ShapeFailure, ShapeUnknown

    if isinstance(error, ShapeFailure):
        failure = error
    else:
        failure = ShapeUnknown()
    if isinstance(failure, ShapeUnknown):
        logger.exception("太素坊操作失败: 用户 {} 请求 {}", context.game_user_id, context.request_id)
    await send_player_markdown(
        {"原因": failure.text()},
        exit_key=exit_key,
    )


@GameCommand.command(
    cmd="易形",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "地表",
        "help": {
            "category": "特殊地点",
            "usage": ("易形",),
            "order": 72,
        
            "text": "消耗一枚两仪易形丹;已有道侣关系保持不变"},
    },
)
async def change_gender(
    game_user_id: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.yixing
    try:
        result = await feature.change(game_user_id, message_context.request_id)
        await send_player_markdown(
            {
                "姓名": markdown_literal(result.name),
                "丹药": markdown_literal(result.medicine_name),
                "原性别": markdown_literal(result.gender_before),
                "现性别": markdown_literal(result.gender_after),
            },
            exit_key="易形-成功",
        )
    except (YixingError, YixingConflictError) as exc:
        await _send_failure("易形-失败", exc, message_context)


@GameCommand.command(
    cmd="化形",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "特殊地点",
            "usage": ("化形 人族", "化形 <族名>"),
            "order": 73,
        
            "text": "消耗一枚万化易形丹;修行, 构筑与道侣关系保持不变"},
    },
)
async def reshape_race(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    features = current_game_services().features
    # 族名不含空格，整段去掉命令词后的文本就是目标种族。
    wanted = " ".join(str(message or "").split())
    try:
        result = await features.fanben.change(game_user_id, message_context.request_id, wanted)
        before = features.zhongzu.find(result.race_before)
        after = features.zhongzu.find(result.race_after)
        await send_player_markdown(
            {
                "姓名": markdown_literal(result.name),
                "丹药": markdown_literal(result.medicine_name),
                "原种族": race_values(result.race_before, before.number if before else ""),
                "现种族": race_values(result.race_after, after.number if after else ""),
            },
            exit_key="化形-成功",
        )
    except (FanbenError, FanbenConflictError) as exc:
        await _send_failure("化形-失败", exc, message_context)


__all__ = []
