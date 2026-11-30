"""玩家帮助二级组件。"""

from __future__ import annotations

# 多分支命令与帮助同类（都是命令导航）；显式导入才会注册。
from . import branches  # noqa: F401

from plugins.xiuxian.game.app import current_game_services

from ...command import GameCommand
from . import md_reply


@GameCommand.command(
    cmd=("帮助","菜单"),
    metadata={
        "scope": "通用",
        "guard_rule": "始终可用",
        "help": {
            "category": "查看与工具",
            "usage": ("帮助", "帮助 分类", "帮助 命令"),
            "order": 0,
        
            "text": "只读,什么也不改动"},
    },
)
async def help_command(message: str) -> None:
    await md_reply.send_help(message)


@GameCommand.command(
    cmd="help",
    metadata={
        "scope": "通用",
        "guard_rule": "始终可用",
        # 刻意不写 help 块：这条命令不参与「帮助」的分类联动，也不出现在帮助页里。
        "hidden": True,
    },
)
async def id_help_command(message: str) -> None:
    """将用法参数中的正式实体名称替换为编号。"""

    aliases = current_game_services().features.chakan_wupin.id_alias_table()
    await md_reply.send_help(message, nav="help", aliases=aliases)


__all__ = []
