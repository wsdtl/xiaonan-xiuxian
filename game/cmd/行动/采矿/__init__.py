"""采矿：采矿/挖矿与结束两条命令。"""
from __future__ import annotations

from game.app import current_game_services
from game.features.caikuang import OreGatheringFeatureError

from ...command import GameCommand
from ...reply_composer import send_game_reply
from launch.adapter import MessageContext
from . import reply

async def _render(
    user_id: str, message_context: MessageContext, *, exiting: bool
) -> None:
    feature = current_game_services().features.caikuang
    try:
        entry = await (
            feature.exit(user_id, message_context.request_id)
            if exiting
            else feature.enter_bare(user_id, message_context.request_id)
        )
    except OreGatheringFeatureError as exc:
        await send_game_reply(
            reply.error(feature.copy(), str(exc), feature.format_actions())
        )
        return
    if entry.kind == "started" and entry.started is not None:
        await send_game_reply(
            reply.started(feature.copy(), entry.started, feature.started_actions())
        )
    elif entry.kind == "progress" and entry.progress is not None:
        await send_game_reply(
            reply.progress(
                feature.copy(),
                feature,
                entry.progress,
                feature.progress_actions(entry.progress.can_end),
            )
        )
    elif entry.kind == "settlement" and entry.settlement is not None:
        await send_game_reply(
            reply.settlement(
                feature.copy(),
                feature,
                entry.settlement,
                feature.settlement_actions(),
            )
        )


@GameCommand.fullmatch(
    cmd=("采矿", "挖矿"),
    metadata={
        "hosting": {"activity": "采矿", "phase": "start"},
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "行动",
            "summary": "开始或查看当前采矿",
            "usage": ("采矿",),
            "side_effect": "空闲时开始采矿；进行中查看进度；已结算后再次开始新采矿",
            "order": 39,
        },
    },
)
async def ore_root(user_id: str, message_context: MessageContext) -> None:
    await _render(user_id, message_context, exiting=False)


@GameCommand.fullmatch(
    cmd=("结束采矿", "结束挖矿", "挖矿结束", "采矿结束"),
    metadata={
        "hosting": {"activity": "采矿", "phase": "end"},
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "行动",
            "summary": "结束当前进行中的采矿并查看单屏总结",
            "usage": ("结束采矿",),
            "side_effect": "立即结算当前进行中的采矿；已结束后不重放旧总结",
            "order": 40,
        },
    },
)
async def ore_end(user_id: str, message_context: MessageContext) -> None:
    await _render(user_id, message_context, exiting=True)


__all__ = []
