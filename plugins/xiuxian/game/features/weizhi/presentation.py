"""位置展示 JSON 到玩法内部契约的严格适配。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from string import Formatter
from types import MappingProxyType

from plugins.xiuxian.game.core.data import JsonDataError, positive_int, strict_text
from plugins.xiuxian.game.features.button_definitions import button_command
from plugins.xiuxian.game.core.data import require_mapping

from .contracts import PositionAction


@dataclass(frozen=True)
class ButtonTemplate:
    page: str
    condition: str
    function: str
    action_id: str
    command: str
    label: str
    behavior: str
    style: str


@dataclass(frozen=True)
class PositionPresentation:
    rounding_step: int
    open_functions: frozenset[str]
    directions: Mapping[tuple[int, int], str]
    buttons: tuple[ButtonTemplate, ...]


def load_position_presentation(
    dataset: Mapping[str, object],
) -> PositionPresentation:
    """把完整位置展示数据集一次转换为不可变玩法配置。"""

    _require_keys(
        dataset,
        {
            "距离与方向",
            "附近",
            "地点功能",
        },
        "位置展示数据集",
    )
    distance_and_direction = require_mapping(
        dataset["距离与方向"], "世界/展示/规则/距离与方向.json"
    )
    _require_keys(
        distance_and_direction,
        {"距离", "方向"},
        "距离与方向",
    )
    distance = require_mapping(distance_and_direction["距离"], "距离与方向.距离")
    _require_keys(distance, {"约数步长"}, "距离与方向.距离")
    function_buttons = _button_templates(
        dataset["地点功能"],
        "世界/展示/按钮/地点功能.json",
        function_buttons=True,
    )
    nearby_buttons = _button_templates(
        dataset["附近"],
        "世界/展示/按钮/附近.json",
    )
    buttons = function_buttons + nearby_buttons
    identities = tuple((item.page, item.action_id) for item in buttons)
    if len(identities) != len(set(identities)):
        raise JsonDataError("位置展示存在重复的页面按钮编号")

    return PositionPresentation(
        rounding_step=positive_int(distance["约数步长"], "距离与方向.距离.约数步长"),
        open_functions=frozenset(item.function for item in function_buttons),
        directions=MappingProxyType(_direction_map(distance_and_direction["方向"])),
        buttons=buttons,
    )


def render_action(
    template: ButtonTemplate, variables: Mapping[str, object]
) -> PositionAction:
    return PositionAction(
        action_id=template.action_id,
        command=template.command.format_map(variables),
        behavior=template.behavior,
        style=template.style,
        destination=str(variables.get("地点", "")),
        function=template.function,
        label=template.label.format_map(variables),
    )


def _direction_map(value: object) -> dict[tuple[int, int], str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise JsonDataError("距离与方向.方向必须是字典列表")
    result: dict[tuple[int, int], str] = {}
    for index, raw in enumerate(value):
        row = require_mapping(raw, f"距离与方向.方向[{index }]")
        offset = row.get("偏移")
        if (
            not isinstance(offset, Sequence)
            or isinstance(offset, (str, bytes))
            or len(offset) != 2
            or any(item not in {-1, 0, 1} for item in offset)
        ):
            raise JsonDataError(f"距离与方向.方向[{index }].偏移无效")
        key = (int(offset[0]), int(offset[1]))
        if key == (0, 0) or key in result:
            raise JsonDataError("位置方向不能包含原点或重复偏移")
        result[key] = strict_text(row.get("名称"), f"距离与方向.方向[{index }].名称")
    expected = {(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1) if (x, y) != (0, 0)}
    if set(result) != expected:
        raise JsonDataError("位置方向必须完整定义八个方向")
    return result


def _button_templates(
    value: object,
    label: str,
    *,
    function_buttons: bool = False,
) -> tuple[ButtonTemplate, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise JsonDataError(f"{label }必须是字典列表")
    result: list[ButtonTemplate] = []
    for index, raw in enumerate(value):
        row = require_mapping(raw, f"{label }[{index }]")
        allowed = {"编号", "命令", "标签", "行为", "样式"}
        allowed.update({"功能"} if function_buttons else {"页面", "条件"})
        if unknown := set(row) - allowed:
            raise JsonDataError(
                f"{label }[{index }]存在未知字段:{','.join (sorted (unknown ))}"
            )
        page = (
            "地点功能"
            if function_buttons
            else strict_text(row.get("页面"), f"{label }[{index }].页面")
        )
        condition = str(row.get("条件") or "").strip()
        function = (
            strict_text(row.get("功能"), f"{label }[{index }].功能")
            if function_buttons
            else ""
        )
        if page not in {
            "地点功能",
            "概览",
            "修士",
            "地点",
            "地点条目",
        }:
            raise JsonDataError(f"{label }[{index }].页面无效:{page }")
        if condition not in {"", "地表"}:
            raise JsonDataError(f"{label }[{index }].条件无效:{condition }")
        expected_fields = {"地点"} if page == "地点条目" else set()
        action_id = strict_text(row.get("编号"), f"{label }[{index }].编号")
        command = button_command(row, fallback="功能") if function_buttons else row.get("命令")
        action_command, command_fields = _partial_template(
            command,
            f"{label }[{index }].命令",
            expected_fields,
        )
        if command_fields != expected_fields:
            raise JsonDataError(
                f"{label }[{index }]模板字段必须是:"
                f"{','.join (sorted (expected_fields ))or '无'}"
            )
        action_label, label_fields = _partial_template(
            strict_text(row.get("标签"), f"{label }[{index }].标签"),
            f"{label }[{index }].标签",
            expected_fields,
        )
        if label_fields != expected_fields:
            raise JsonDataError(
                f"{label }[{index }]标签字段必须是:"
                f"{','.join (sorted (expected_fields ))or '无'}"
            )
        behavior = strict_text(row.get("行为"), f"{label }[{index }].行为")
        style = strict_text(row.get("样式"), f"{label }[{index }].样式")
        if behavior not in {"callback", "send", "fill", "link"}:
            raise JsonDataError(f"{label }[{index }].行为无效:{behavior }")
        if style not in {"primary", "secondary"}:
            raise JsonDataError(f"{label }[{index }].样式无效:{style }")
        result.append(
            ButtonTemplate(
                page,
                condition,
                function,
                action_id,
                action_command,
                action_label,
                behavior,
                style,
            )
        )
    functions = tuple(item.function for item in result if item.function)
    if len(functions) != len(set(functions)):
        raise JsonDataError(f"{label }不能重复定义同一地点功能")
    return tuple(result)


def _partial_template(
    value: object, label: str, allowed_fields: set[str]
) -> tuple[str, set[str]]:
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
    if not found <= allowed_fields:
        raise JsonDataError(
            f"{label }只能使用模板字段:{','.join (sorted (allowed_fields ))or '无'}"
        )
    return template, found


def _require_keys(value: Mapping[str, object], expected: set[str], label: str) -> None:
    if set(value) == expected:
        return
    missing = expected - set(value)
    unknown = set(value) - expected
    details: list[str] = []
    if missing:
        details.append(f"缺少 {','.join (sorted (missing ))}")
    if unknown:
        details.append(f"多出 {','.join (sorted (unknown ))}")
    raise JsonDataError(f"{label }字段不完整:{';'.join (details )}")
