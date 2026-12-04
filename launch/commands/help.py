"""命令帮助元数据与只读注册表（框架层，任意插件可增量登记）。

框架层只提供"帮助收集"这一个能力，不限制分类；分类显示顺序由调用方通过
`prefer_category_order` 指定，未列出的分类按注册顺序追加。这样插件变多时
帮助能自然增量，不需要改动框架。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass


def _normalize_text(value: object) -> str:
    return " ".join(str(value or "").split())


@dataclass(frozen=True)
class HelpSpec:
    """一条玩家可见命令的分类、用法和顺序。"""

    category: str
    usage: tuple[str, ...]
    order: int = 100
    text: str = ""

    def __post_init__(self) -> None:
        category = _normalize_text(self.category)
        usage = tuple(value for raw in self.usage if (value := _normalize_text(raw)))
        if not category:
            raise ValueError("命令帮助必须有分类")
        if not usage:
            raise ValueError("命令帮助至少需要一种写法")
        if isinstance(self.order, bool) or int(self.order) < 0:
            raise ValueError("命令帮助顺序不能小于零")
        object.__setattr__(self, "category", category)
        object.__setattr__(self, "usage", usage)
        object.__setattr__(self, "order", int(self.order))
        object.__setattr__(self, "text", _normalize_text(self.text))


@dataclass(frozen=True)
class CommandHelpEntry:
    command: str
    aliases: tuple[str, ...]
    spec: HelpSpec
    source_module: str = ""


class HelpRegistry:
    """收集命令注册时声明的帮助，不保存玩家状态。"""

    def __init__(self, category_order: Sequence[str] = ()) -> None:
        self._entries: dict[str, CommandHelpEntry] = {}
        self._commands: dict[str, str] = {}
        self._category_order: list[str] = [_normalize_text(c) for c in category_order]
        self._seen_categories: list[str] = []

    def prefer_category_order(self, order: Sequence[str]) -> None:
        """设置分类的优先显示顺序；未列出的分类按注册顺序追加。"""

        self._category_order = [_normalize_text(c) for c in order]

    def register(
        self,
        commands: str | Sequence[str],
        spec: HelpSpec,
        *,
        source_module: str = "",
    ) -> CommandHelpEntry:
        normalized = _commands(commands)
        primary = normalized[0]
        owner = _normalize_text(source_module)
        entry = CommandHelpEntry(primary, normalized[1:], spec, owner)
        existing = self._entries.get(primary)
        if existing is not None:
            if existing.source_module != owner:
                raise ValueError(f"命令帮助重复且定义不一致:{primary}")
            self._remove_entry(primary)
        for command in normalized:
            occupied = self._commands.get(command.casefold())
            if occupied is not None:
                raise ValueError(f"帮助命令或别名重复:{command} -> {occupied}")
        self._entries[primary] = entry
        for command in normalized:
            self._commands[command.casefold()] = primary
        if spec.category not in self._seen_categories:
            self._seen_categories.append(spec.category)
        return entry

    def _remove_entry(self, primary: str) -> None:
        entry = self._entries.pop(primary, None)
        if entry is None:
            return
        for command in (entry.command, *entry.aliases):
            self._commands.pop(command.casefold(), None)

    def find(self, command: object) -> CommandHelpEntry | None:
        primary = self._commands.get(_normalize_text(command).casefold())
        return self._entries.get(primary) if primary is not None else None

    def categories(self) -> tuple[str, ...]:
        populated = {entry.spec.category for entry in self._entries.values()}
        ordered = [category for category in self._category_order if category in populated]
        extra = [
            category
            for category in self._seen_categories
            if category in populated and category not in ordered
        ]
        return tuple(ordered + extra)

    def in_category(self, category: object) -> tuple[CommandHelpEntry, ...]:
        normalized = _normalize_text(category)
        return tuple(
            sorted(
                (
                    entry
                    for entry in self._entries.values()
                    if entry.spec.category == normalized
                ),
                key=lambda entry: (entry.spec.order, entry.command),
            )
        )

    def entries(self) -> tuple[CommandHelpEntry, ...]:
        category_index = {category: index for index, category in enumerate(self.categories())}
        return tuple(
            sorted(
                self._entries.values(),
                key=lambda entry: (
                    category_index.get(entry.spec.category, len(category_index)),
                    entry.spec.order,
                    entry.command,
                ),
            )
        )


def _commands(commands: str | Sequence[str]) -> tuple[str, ...]:
    values: Iterable[object] = (commands,) if isinstance(commands, str) else commands
    normalized = tuple(command for raw in values if (command := _normalize_text(raw)))
    if not normalized:
        raise ValueError("命令帮助只能绑定显式命令")
    if len(normalized) != len({command.casefold() for command in normalized}):
        raise ValueError("同一命令帮助中不能重复声明命令或别名")
    return normalized


help_registry = HelpRegistry()


__all__ = [
    "CommandHelpEntry",
    "HelpRegistry",
    "HelpSpec",
    "help_registry",
]
