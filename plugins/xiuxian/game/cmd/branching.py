"""正文的「一键多分支」解析与命令字段投影。

三套写法（只看结构，不查命令表）：
- 共享尾：`去|前往 天衡城` -> 两条都带 天衡城；只有最后一段可带参数。
- 全量：`查看 清心散|小还丹` -> 每段原样作为一条命令；裸段也可以。
- 共享头：`>使用 黄品功法 1|2|3` -> 第一段最后一个词是第一个值，前面全是前缀。

分支控件只按结构解析、只出菜单；不查命令是否存在、不判断能否执行、不发送。
命令参数由各命令解释，分支解析原样保留名称和编号。
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from message.md_templates import markdown_literal

BRANCH_PATTERN = re.compile(r"^(?P<text>[^\n]*\|[^\n]*)$")
_SHARED_HEAD_MARKER = ">"


class BranchParseError(ValueError):
    """分支串不符合三套写法之一。"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class TooFewBranches(BranchParseError):
    def __init__(self) -> None:
        super().__init__("分支不足")

    def text(self) -> str:
        return "分支至少要有两条."


class EmptyBranch(BranchParseError):
    def __init__(self) -> None:
        super().__init__("空分支")

    def text(self) -> str:
        return "分支段不能为空."


class SharedTailPosition(BranchParseError):
    def __init__(self) -> None:
        super().__init__("共享尾参数位置错误")

    def text(self) -> str:
        return "共享尾写法里只有最后一段可以带参数."


class SharedHeadPrefix(BranchParseError):
    def __init__(self) -> None:
        super().__init__("共享头缺少前缀或首值")

    def text(self) -> str:
        return "共享头写法第一段必须包含前缀和第一个值."


class SharedHeadMultiple(BranchParseError):
    def __init__(self) -> None:
        super().__init__("共享头含多个值")

    def text(self) -> str:
        return "共享头写法后面每段只能是一个值."


class BranchUnknown(BranchParseError):
    def __init__(self) -> None:
        super().__init__("分支解析失败")

    def text(self) -> str:
        return "暂时无法解析分支写法."


def parse_branches(value: object) -> tuple[str, ...]:
    """把分支串按结构还原成命令列表；不查命令表。"""

    text = " ".join(str(value or "").split())
    if not text or "|" not in text:
        raise TooFewBranches()
    if text.startswith(_SHARED_HEAD_MARKER):
        return _shared_head(text[len(_SHARED_HEAD_MARKER) :].strip())
    segments = _segments(text)
    if " " in segments[0]:
        return _full(segments)
    return _shared_tail(segments)


def _segments(text: object) -> tuple[str, ...]:
    segments = tuple(part.strip() for part in str(text or "").split("|"))
    if any(not part for part in segments):
        raise EmptyBranch()
    if len(segments) < 2:
        raise TooFewBranches()
    return segments


def _shared_tail(segments: tuple[str, ...]) -> tuple[str, ...]:
    if any(" " in part for part in segments[:-1]):
        raise SharedTailPosition()
    _last_word, separator, tail = segments[-1].partition(" ")
    shared = tail if separator else ""
    commands = [
        f"{part } {shared }".strip() if shared else part for part in segments[:-1]
    ]
    commands.append(segments[-1])
    return _finish(commands)


def _full(segments: tuple[str, ...]) -> tuple[str, ...]:
    return _finish(segments)


def _shared_head(text: str) -> tuple[str, ...]:
    segments = _segments(text)
    prefix, separator, first_value = segments[0].rpartition(" ")
    if not separator or not prefix or not first_value:
        raise SharedHeadPrefix()
    if any(" " in arg for arg in segments[1:]):
        raise SharedHeadMultiple()
    commands = [segments[0]]
    commands.extend(f"{prefix } {arg }" for arg in segments[1:])
    return _finish(commands)


def _finish(commands: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    unique: list[str] = []
    for command in commands:
        value = command.strip()
        if value and value not in unique:
            unique.append(value)
    if len(unique) < 2:
        raise TooFewBranches()
    return tuple(unique)


def branch_values(choices: Iterable[tuple[str, str]]) -> dict[str, object]:
    return {
        "命令列表": [
            {
                "序号": index,
                "名称": markdown_literal(label),
                "命令": command,
            }
            for index, (label, command) in enumerate(choices, start=1)
        ],
    }


__all__ = [
    "BRANCH_PATTERN",
    "BranchParseError",
    "branch_values",
    "parse_branches",
]
