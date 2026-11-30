"""道侣展示 JSON 的严格玩法适配。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from string import Formatter

from plugins.xiuxian.game.core.data import JsonDataError, strict_text
from plugins.xiuxian.game.features.button_definitions import button_command
from plugins.xiuxian.game.core.data import require_mapping

from .contracts import CompanionAction


@dataclass(frozen=True)
class CompanionButton:
    page: str
    condition: str
    action_id: str
    command: str
    behavior: str
    style: str


def load_companion_presentation(
    dataset: Mapping[str, object],
) -> tuple[CompanionButton, ...]:
    if set(dataset) != {"道侣"}:
        raise JsonDataError("道侣展示只允许道侣按钮")
    buttons = _buttons(dataset["道侣"])
    identities = tuple((button.page, button.action_id) for button in buttons)
    if len(identities) != len(set(identities)):
        raise JsonDataError("同一道侣页面不能重复使用按钮编号")
    return buttons


def render_action(button: CompanionButton, companion_id: str) -> CompanionAction:
    variables = {"道侣": companion_id}
    return CompanionAction(
        button.action_id,
        button.command.format_map(variables),
        button.behavior,
        button.style,
    )


def _buttons(value: object) -> tuple[CompanionButton, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise JsonDataError("玩法/道侣/展示/按钮/道侣.json必须是字典列表")
    result: list[CompanionButton] = []
    for index, raw in enumerate(value):
        row = require_mapping(raw, f"道侣按钮[{index }]")
        if unknown := set(row) - {
            "页面",
            "条件",
            "编号",
            "命令",
            "行为",
            "样式",
        }:
            raise JsonDataError(
                f"道侣按钮[{index }]存在未知字段:{','.join (sorted (unknown ))}"
            )
        page = strict_text(row.get("页面"), f"道侣按钮[{index }].页面")
        if page not in {
            "查看",
            "交谈",
            "赠礼",
            "邀约",
            "暂别",
        }:
            raise JsonDataError(f"道侣按钮[{index }]页面无效:{page }")
        condition = str(row.get("条件") or "").strip()
        if condition not in {"", "可邀约", "同行中"}:
            raise JsonDataError(f"道侣按钮[{index }]条件无效:{condition }")
        command_fields = set() if page == "暂别" else {"道侣"}
        command = _template(
            button_command(row),
            f"道侣按钮[{index }].命令",
            command_fields,
        )
        behavior = strict_text(row.get("行为"), f"道侣按钮[{index }].行为")
        style = strict_text(row.get("样式"), f"道侣按钮[{index }].样式")
        if behavior not in {"callback", "send", "fill", "link"}:
            raise JsonDataError(f"道侣按钮[{index }]行为无效:{behavior }")
        if style not in {"primary", "secondary"}:
            raise JsonDataError(f"道侣按钮[{index }]样式无效:{style }")
        result.append(
            CompanionButton(
                page,
                condition,
                strict_text(row.get("编号"), f"道侣按钮[{index }].编号"),
                command,
                behavior,
                style,
            )
        )
    return tuple(result)


def _template(value: object, label: str, fields: set[str]) -> str:
    template = strict_text(value, label)
    found: set[str] = set()
    try:
        for _, field_name, format_spec, conversion in Formatter().parse(template):
            if field_name is None:
                continue
            if not field_name or format_spec or conversion:
                raise ValueError
            found.add(field_name)
    except ValueError as exc:
        raise JsonDataError(f"{label }包含无效模板") from exc
    if found != fields:
        raise JsonDataError(
            f"{label }模板字段必须是:{','.join (sorted (fields ))or '无'}"
        )
    return template


__all__ = ["CompanionButton", "load_companion_presentation", "render_action"]
