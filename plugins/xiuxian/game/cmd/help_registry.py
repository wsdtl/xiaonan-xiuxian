"""xiuxian 帮助分类顺序。

帮助系统本体已上提到框架层 `launch.commands.help`；本模块只声明修仙自己的
分类显示顺序，并把框架层符号重新导出，保持既有 `from .help_registry import ...` 不变。
"""

from __future__ import annotations

from launch.commands.help import (
    CommandHelpEntry,
    HelpRegistry,
    HelpSpec,
    help_registry,
)

HELP_CATEGORY_ORDER = (
    "查看与工具",
    "修行",
    "关系",
    "行动",
    "战斗",
    "炼制",
    "宗门",
    "活动",
    "特殊地点",
    "后台入口",
)

help_registry.prefer_category_order(HELP_CATEGORY_ORDER)


__all__ = [
    "HELP_CATEGORY_ORDER",
    "CommandHelpEntry",
    "HelpRegistry",
    "HelpSpec",
    "help_registry",
]
