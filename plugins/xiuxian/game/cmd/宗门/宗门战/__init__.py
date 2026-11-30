"""宗门战：一个根命令 + 接受/拒绝/撤回。"""

from __future__ import annotations


from message import ActionCall
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.zongmen_zhan import SectWarError

from ...battle_flow import run_active_battle
from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext
from . import reply

#: 接受开战的占位表情；换图只改这一处。
STICKER = "static/images/active/宗门战.png"


def _feature():
    return current_game_services().features.zongmen_zhan


def _calls(actions) -> dict[str, ActionCall]:
    return {
        action.action_id: ActionCall(
            action.action_id, action.command,
            behavior=action.behavior, style=action.style,
        )
        for action in actions
    }


async def _view(game_user_id: str, message_context: MessageContext, raw: str) -> None:
    feature = _feature()
    try:
        if raw == "接受":
            # 真正开战：先甩占位表情，再接受并主动推结果页；拒绝/撤回仍是普通回包。
            await run_active_battle(
                sticker=STICKER,
                game_user_id=game_user_id,
                exit_key="宗门战-回应",
                action=lambda: feature.accept(
                    game_user_id, message_context.request_id
                ),
                page=reply.view_values,
                request_id=message_context.request_id,
                target=message_context.reply_target,
            )
            return
        if raw in {"拒绝", "撤回"}:
            method = {
                "拒绝": feature.reject,
                "撤回": feature.withdraw,
            }[raw]
            value = await method(game_user_id, message_context.request_id)
            await send_player_markdown(
                reply.view_values(value), exit_key="宗门战-回应",
                calls=_calls(feature.actions(value.status)), use_exit_fallback=True,
            )
            return
        parts = raw.split()
        if len(parts) == 1:
            value = await feature.challenge(
                game_user_id, parts[0], message_context.request_id
            )
            await send_player_markdown(
                reply.view_values(value),
                exit_key="宗门战-约战",
                calls=_calls(feature.actions(value.status)),
                use_exit_fallback=True,
            )
            return
        if not raw:
            try:
                value = await feature.current(game_user_id, message_context.request_id)
            except SectWarError as exc:
                if exc.code != "no_active":
                    raise
                await send_player_markdown({}, exit_key="宗门战-介绍")
                return
            await send_player_markdown(
                reply.view_values(value),
                exit_key="宗门战-状态",
                calls=_calls(feature.actions(value.status)),
                use_exit_fallback=True,
            )
            return
        await send_player_markdown(reply.error_values(usage=True), exit_key="宗门战-失败")
    except SectWarError as exc:
        await send_player_markdown(reply.error_values(exc), exit_key="宗门战-失败")


@GameCommand.command(
    cmd="宗门战",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "宗门",
            "usage": (
                "宗门战",
                "宗门战 对方宗门",
                "宗门战 接受",
                "宗门战 拒绝",
                "宗门战 撤回",
            ),
            "order": 1,
        
            "text": "无押注;接受后立即开战;胜负只记战报,系统不代管玩家间赔偿"},
    },
)
async def sect_war_root(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    await _view(game_user_id, message_context, str(message or "").strip())


__all__ = []
