"""人物与当前同行道侣的自动用药开关命令。"""

from __future__ import annotations

from launch import logger
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.fudan import (
    AutoMedicineRequest,
    MedicineFailure,
    MedicineUnknown,
)
from launch.adapter import MessageContext

from ...command import GameCommand
from ...message_dispatch import send_player_markdown


async def _setting(
    target: str, game_user_id: str, message: str, request_id: str,
    *, invalid_exit: str, failure_exit: str, success_exit: str,
) -> None:
    value = message.strip()
    if value not in {"开", "关"}:
        await send_player_markdown({}, exit_key=invalid_exit)
        return
    feature = current_game_services().features.fudan
    try:
        result = await feature.set_automatic(
            AutoMedicineRequest(game_user_id, request_id, target, value == "开")
        )
    except MedicineFailure as exc:
        await send_player_markdown(
            {"原因": exc.text()},
            exit_key=failure_exit,
        )
        return
    except Exception:  # noqa: BLE001 - 设置失败也回复提示，不抛给调用方
        logger.exception("自动用药设置异常，账号={}，请求={}", game_user_id, request_id)
        await send_player_markdown(
            {"原因": MedicineUnknown().text()},
            exit_key=failure_exit,
        )
        return
    await send_player_markdown(
        {"已开启": result.enabled, "对象": markdown_literal(result.target_name)},
        exit_key=success_exit,
    )


@GameCommand.command(
    cmd=("自动用药", "人药"),
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "修行",
            "usage": (
                "自动用药 开",
                "自动用药 开或关",
            ),
            "order": 100,

            "text": "只改变人物开关,不影响道侣"},
    },
)
async def set_character_automatic(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    await _setting(
        "人物", game_user_id, message, message_context.request_id,
        invalid_exit="自动用药-写法错误",
        failure_exit="自动用药-失败",
        success_exit="自动用药-成功",
    )


@GameCommand.command(
    cmd=("侣药", "道侣自动用药"),
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "修行",
            "usage": (
                "道侣自动用药 开",
                "道侣自动用药 开或关",
            ),
            "order": 110,

            "text": "只改变当前同行道侣开关,不影响人物"},
    },
)
async def set_companion_automatic(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    await _setting(
        "道侣", game_user_id, message, message_context.request_id,
        invalid_exit="侣药-写法错误",
        failure_exit="侣药-失败",
        success_exit="侣药-成功",
    )


__all__ = []
