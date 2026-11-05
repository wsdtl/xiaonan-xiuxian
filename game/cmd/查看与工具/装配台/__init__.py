"""装配台只提供整套方案入口、导入和清单公开开关。"""

from typing import Any

from game.app import current_game_services
from game.features.zhuangpei import ZhuangpeiFeatureError
from launch.adapter import MessageContext
from launch.paths import public_url

from ...command import GameCommand
from . import reply
from .site import router
from ...reply_composer import send_game_reply


@GameCommand.fullmatch(
    cmd="装配台",
    metadata={
        "scope": "通用",
        "guard_rule": "始终可用",
        "help": {
            "category": "查看与工具",
            "summary": "打开公开的整套装配工具",
            "usage": ("装配台",),
            "side_effect": "只读",
            "order": 70,
        },
    },
)
async def assembly(manager: Any) -> None:
    await send_game_reply(
        reply.entry(
            current_game_services().features.zhuangpei.copy(), public_url("assembly")
        )
    )


@GameCommand.fullmatch(
    cmd="我的装配",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "summary": "查看当前整套装配及装配码",
            "usage": ("我的装配",),
            "side_effect": "只读",
            "order": 71,
        },
    },
)
async def my_assembly(game_user_id: str, manager: Any) -> None:
    feature = current_game_services().features.zhuangpei
    try:
        await send_game_reply(
            reply.scheme(feature.copy()["当前"], await feature.current(game_user_id))
        )
    except ZhuangpeiFeatureError as exc:
        await send_game_reply(reply.error(str(exc)))


@GameCommand.command(
    cmd="导入装配",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "查看与工具",
            "summary": "校验并一次性导入整套装配",
            "usage": ("导入装配 装配码",),
            "side_effect": "替换整套装配，按规则消耗库存；空槽清除原装配；同一请求编号绑定同一份装配码",
            "order": 72,
        },
    },
)
async def import_assembly(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    feature = current_game_services().features.zhuangpei
    try:
        value = await feature.import_from_text(
            game_user_id, message_context.request_id, message
        )
        await send_game_reply(reply.scheme(feature.copy()["成功"], value))
    except ZhuangpeiFeatureError as exc:
        await send_game_reply(
            reply.error(str(exc), "可发送「我的装配」查看当前装配与最新装配码。")
        )


__all__ = ["router"]
