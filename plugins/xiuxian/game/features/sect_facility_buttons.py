"""藏经阁与万珍殿的共用分页按钮定义。"""

from plugins.xiuxian.game.core.data import JsonDataError

from .button_definitions import Button, project_unique_buttons

DUNGEON_BUTTON_KEYS = ("条件", "编号", "命令", "行为", "样式")


def project_dungeon_buttons(value: object, label: str) -> tuple[Button, ...]:
    """宗门两处（藏经阁 / 万珍殿）共用的按钮投影。

    统一投影与洞天按钮列，使用 project_unique_buttons 的唯一性与必填校验。
    """

    buttons = project_unique_buttons(value, label=label, keys=DUNGEON_BUTTON_KEYS)
    if any(button["条件"] not in {"", "有上一页", "有下一页"} for button in buttons):
        raise JsonDataError(f"{label}存在未知分页条件")
    return buttons
