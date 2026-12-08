"""玩法按钮定义的字段投影与共用校验。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any

from plugins.xiuxian.game.core.data import JsonDataError, require_mapping

# 按钮 JSON 的固定字段；顺序即投影顺序。
BUTTON_KEYS = ("页面", "条件", "编号", "名称", "命令", "行为", "样式")

Button = Mapping[str, str]


def button_command(
    row: Mapping[str, object], *, fallback: str = "名称"
) -> str:
    """按钮命令：显式「命令」优先，缺省回退到标签列。

    fallback 是标签列名：普通按钮是「名称」，地点功能按钮是「功能」
    （功能名就是该按钮默认要发的命令）。两者都为空才返回空串，交给调用方报错。
    """

    for key in ("命令", fallback):
        value = row.get(key)
        text = str(value or "").strip()
        if text:
            return text
    return ""


def require_sequence(value: object, label: str) -> Sequence[Any]:
    """要求 `value` 是列表；字符串与字节串不算列表。"""

    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise JsonDataError(f"{label }必须是字典列表")
    return value


def project_buttons(
    rows: object,
    *,
    label: str,
    keys: tuple[str, ...] = BUTTON_KEYS,
) -> tuple[Button, ...]:
    """按固定字段把按钮行投影为只读文本映射。

    只做形状与字段抽取，不做任何语义校验；唯一性、页面和条件白名单由调用方
    按各自口径校验，以保持原有报错信息与判定宽度不变。

    `keys` 决定投影列。缺列的按钮族（例如宗门系不带「条件」、园区按钮不带「位置」
    代替「页面」）传入自己的列定义，避免凭空多出下游不认识的键。
    """

    result: list[Button] = []
    for row in require_sequence(rows, label):
        value = require_mapping(row, f"{label }[]")
        result.append(
            MappingProxyType(
                {
                    key: (
                        button_command(value)
                        if key == "命令"
                        else str(value.get(key) or "").strip()
                    )
                    for key in keys
                }
            )
        )
    return tuple(result)

#: 按钮「行为」的白名单。
BUTTON_BEHAVIORS = frozenset({"callback", "send", "fill", "link"})
#: 按钮「样式」的白名单。
BUTTON_STYLES = frozenset({"primary", "secondary"})


def require_button_behavior_style(
    behavior: object, style: object, label: str
) -> tuple[str, str]:
    """校验按钮「行为」与「样式」都在白名单内，返回规范化后的两值。

    道侣 / 位置 / 铜雀台三处各自散写 `if behavior not in BUTTON_BEHAVIORS` +
    `if style not in BUTTON_STYLES` 两行，逐字同构、只差报错前缀。收口到这里，
    `label` 由调用方按各自领域传入（如「道侣按钮[0]」「铜雀台按钮[0]」），
    报错文案保持一致，白名单不再散落。
    """

    behavior_text = str(behavior or "").strip()
    style_text = str(style or "").strip()
    if behavior_text not in BUTTON_BEHAVIORS:
        raise JsonDataError(f"{label }行为无效:{behavior_text}")
    if style_text not in BUTTON_STYLES:
        raise JsonDataError(f"{label }样式无效:{style_text}")
    return behavior_text, style_text


def project_unique_buttons(
    rows: object,
    *,
    label: str,
    keys: tuple[str, ...],
) -> tuple[Button, ...]:
    """投影按钮并校验编号唯一、必填齐全、行为在白名单内。

    宗门系两处（藏经阁 / 万珍殿）的按钮校验逐字节相同，收在这里；
    需要不同唯一性口径的玩法仍走 project_buttons 后自行校验。
    """

    result = project_buttons(rows, label=label, keys=keys)
    if len({button["编号"] for button in result}) != len(result):
        raise JsonDataError(f"{label }按钮编号不能重复")
    if any(
        not button["编号"]
        or not button["命令"]
        or button["行为"] not in BUTTON_BEHAVIORS
        or button["样式"] not in BUTTON_STYLES
        for button in result
    ):
        raise JsonDataError(f"{label }存在不完整按钮")
    return result
