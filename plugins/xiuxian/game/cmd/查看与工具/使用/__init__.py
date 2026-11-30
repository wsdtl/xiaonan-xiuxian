"""物品统一使用入口：只查使用档案，按端口转发。"""

from __future__ import annotations


from launch import logger
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.presentation import ItemRefError
from plugins.xiuxian.game.features.shiyong import UseError
from plugins.xiuxian.game.features.shiyong.failures import UseSyntax

from ...branching import branch_values
from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from ...use_reply import completed_values, redirect_label
from launch.adapter import MessageContext


@GameCommand.command(
    cmd="使用",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "查看与工具",
            "usage": (
                "使用 黄品荆棘 1",
                "使用 青苔石乳 2",
                "使用 长生蕴道树",
                "使用 小还丹",
                "使用 黄品叠翠盘根阵",
            ),
            "order": 15,
        
            "text": "按使用档案执行;阵法入槽可替换旧阵,正式战一次性消耗,切磋不消耗"},
    },
)
async def use_item(
    game_user_id: str,
    message: str,
    message_context: MessageContext,
) -> None:
    feature = current_game_services().features.shiyong
    try:
        entry = await feature.enter(game_user_id, message_context.request_id, message)
        if entry.kind == "redirect" and entry.redirect is not None:
            redirect = entry.redirect
            short_help = redirect.kind in {"突破丹", "材料", "灵石"}
            await send_player_markdown(
                {
                    **_redirect_values(redirect.kind),
                    **branch_values(
                        (redirect_label(command, short_help=short_help), command)
                        for command in redirect.commands
                    ),
                },
                exit_key="使用-跳转",
            )
        elif entry.kind == "branch":
            choices = (
                ((action.label, action.command) for action in entry.actions)
                if entry.actions
                else ((command, command) for command in entry.commands)
            )
            values = branch_values(choices)
            await send_player_markdown(
                {**values, "命令列表有值": bool(values["命令列表"])},
                exit_key="使用-候选",
            )
        elif entry.kind == "outcome" and entry.result is not None:
            await send_player_markdown(
                completed_values(entry.result),
                exit_key="使用-完成",
            )
    except UseError as exc:
        values = _failure_values(exc)
        if values["其他失败"] and exc.code != "unsupported_item":
            logger.exception("物品使用失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
        await send_player_markdown(values, exit_key="使用-失败")
    except ItemRefError:
        await send_player_markdown(_failure_values(UseSyntax()), exit_key="使用-失败")


_REDIRECT_KINDS = (
    "突破丹", "守真定契丹", "生育丹", "九霄补天丹",
    "两仪易形丹", "万化易形丹", "灵根重铸丹", "材料", "灵石", "不可使用",
)


def _redirect_values(kind: str) -> dict[str, bool]:
    if kind not in _REDIRECT_KINDS:
        raise ValueError(f"使用规则跳转类型缺少模板分支: {kind}")
    return {key: key == kind for key in _REDIRECT_KINDS}


def _failure_values(error: UseError) -> dict[str, object]:
    from plugins.xiuxian.game.features.shiyong.failures import UseFailure, UseUnknown

    failure = error if isinstance(error, UseFailure) else UseUnknown()
    return {"原因": failure.text(), "其他失败": isinstance(failure, UseUnknown)}
