"""把玩法动作契约转换为公共消息动作。"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Protocol, TypeVar

from message.contracts import ActionCall, SendAction

from ..features.weizhi import PositionAction



class CommandAction(Protocol):
    """命令回复可消费的交互契约。"""

    action_id: str
    command: str
    behavior: str
    style: str


_Action = TypeVar("_Action", bound=CommandAction)


def message_actions(
    values: Iterable[_Action], *, label_for: Callable[[_Action], str],
) -> tuple[SendAction, ...]:
    """保持玩法给出的顺序，把动作转换为协议中立按钮。"""

    return tuple(
        SendAction(
            value.action_id,
            label_for(value),
            value.command,
            behavior=value.behavior,
            style=value.style,
        )
        for value in values
    )


def position_actions(values: Iterable[PositionAction]) -> tuple[SendAction, ...]:
    return message_actions(values, label_for=_position_label)


def _position_label(action: PositionAction) -> str:
    return action.label


class DungeonPageAction(Protocol):
    action_id: str
    condition: str
    command: str
    behavior: str
    style: str


def dungeon_page_actions(values: Iterable[DungeonPageAction]) -> tuple[SendAction, ...]:
    return tuple(
        SendAction(
            value.action_id,
            page_button_label(previous=value.condition == "有上一页")
            if value.condition else navigation_button_label("宗门广场"),
            value.command,
            behavior=value.behavior,
            style=value.style,
        )
        for value in values
    )


def action_calls(values: Iterable[CommandAction]) -> dict[str, ActionCall]:
    """把玩法动作契约转成模板 call 的解析表；标签由模板提供。"""

    return {
        value.action_id: ActionCall(
            value.action_id, value.command,
            behavior=value.behavior, style=value.style,
        )
        for value in values
    }


def _navigation_data() -> Mapping[str, object]:
    from ..app import current_game_services

    data = current_game_services().core.data.dataset("导航规则").get("导航")
    if not isinstance(data, Mapping):
        raise RuntimeError("基础/定义/导航.json 缺少导航数据")
    return data


def page_button_label(*, previous: bool) -> str:
    """渲染聊天分页按钮的标签。"""

    pages = _navigation_data().get("分页")
    if not isinstance(pages, Mapping):
        raise RuntimeError("基础/定义/导航.json 缺分页数据")
    key = "上一页" if previous else "下一页"
    return str(pages[key])


def pagination_actions(
    action_prefix: str, command: str, page: int, page_count: int, *, style: str = "primary",
) -> tuple[SendAction, ...]:
    return tuple(
        SendAction(
            f"{action_prefix}.{direction}", page_button_label(previous=direction == "previous"),
            f"{command} {target}", style=style,
        )
        for direction, target in (
            ("previous", page - 1),
            ("next", page + 1),
        )
        if 1 <= target <= page_count
    )


def navigation_button_label(key: str) -> str:
    """各组件共用的导航标签。"""

    labels = _navigation_data().get("导航")
    if not isinstance(labels, Mapping):
        raise RuntimeError("基础/定义/导航.json 缺导航标签")
    return str(labels[key])


__all__ = [
    "CommandAction", "action_calls", "dungeon_page_actions", "message_actions",
    "navigation_button_label", "page_button_label", "pagination_actions", "position_actions",
]
