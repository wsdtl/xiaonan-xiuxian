"""「一键多分支」的隐藏入口：只把消息交给纯解析器。"""

from __future__ import annotations


from ...branching import (
    BRANCH_PATTERN,
    BranchParseError,
    branch_values,
    parse_branches,
)
from ...command import GameCommand
from ...message_dispatch import send_player_markdown


@GameCommand.regex(
    cmd=BRANCH_PATTERN,
    priority=200,
    block=True,
    metadata={"scope": "通用", "guard_rule": "始终可用", "hidden": True},
)
async def choose_branch(raw_message: str) -> None:
    """回一个只填入、不发送的分支选择菜单。"""

    try:
        commands = parse_branches(raw_message)
    except BranchParseError as exc:
        from ...branching import BranchUnknown

        failure = exc if hasattr(exc, "text") else BranchUnknown()
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="帮助-失败",
        )
        return
    await send_player_markdown(
        branch_values((command, command) for command in commands),
        exit_key="帮助-分支",
    )


__all__ = ["BRANCH_PATTERN", "BranchParseError", "parse_branches"]
