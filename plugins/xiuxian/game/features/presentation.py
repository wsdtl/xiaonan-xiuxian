"""玩法微服务共享的展示数据加载骨架。

每个玩法在自己的 `data/<组件>/展示` 数据集里声明文本与按钮，并由自己的
`presentation.py`（或 `service.py`）解释。各玩法的**校验规则原本就不同**：
文本转换有「裸 `str`」与「`str(value or "")`」两种语义，按钮唯一性有
「全局编号唯一」「同一页面内编号唯一」两种口径，必填页面集合也各自声明。
因此本模块只提供各玩法逐字节相同的那部分骨架：

- 对象与列表的形状校验；
- 按固定字段投影按钮行；
- 按页面与条件筛选按钮，展开命令模板并构造动作五元组；
- 制作页按钮的公共校验，页面与条件白名单由调用方声明传入。

域特有的必填字段、条件白名单和唯一性口径仍由各玩法按自己的数据集声明。
展示格式化属于 `game/cmd`，本模块不承担回复构造。
"""

from __future__ import annotations
from dataclasses import dataclass

from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from types import MappingProxyType
from typing import Any, TypeVar

from plugins.xiuxian.game.core.asset import ItemRef, ItemRefError, format_item_ref, parse_item_ref
from plugins.xiuxian.game.core.data import JsonDataError, require_mapping

# 按钮 JSON 的固定字段；顺序即投影顺序。
BUTTON_KEYS = ("页面", "条件", "编号", "名称", "命令", "行为", "样式")
# 宗门系按钮不带条件列，页面字段语义也不同：宗门主体用「页面」，
# 宗门空间不再有入口与洞天两侧的按钮区分。
BUTTON_KEYS_WITHOUT_CONDITION = ("页面", "编号", "名称", "命令", "行为", "样式")
#: 宗门两处（藏经阁 / 万珍殿）的按钮列：它们按「条件」筛按钮，没有「页面」列。
#: 用 WITHOUT_CONDITION 投影会丢掉「条件」，而这两处的 page_actions 又要读它。
DUNGEON_BUTTON_KEYS = ("条件", "编号", "命令", "行为", "样式")
POSITIONED_BUTTON_KEYS = ("位置", "编号", "名称", "命令", "行为", "样式")
#: 制作页（炼器 / 炼阵）共用的按钮页面集合；炼丹多「列表」、闭关是另一套，不要并进来。
CRAFT_PAGES = frozenset({"总览", "预览", "完成", "格式"})

Button = Mapping[str, str]
_ActionT = TypeVar("_ActionT")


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


def project_unique_buttons(
    rows: object,
    *,
    label: str,
    keys: tuple[str, ...] = BUTTON_KEYS_WITHOUT_CONDITION,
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
        for button in result
    ):
        raise JsonDataError(f"{label }存在不完整按钮")
    return result


def select_buttons(
    buttons: tuple[Button, ...],
    *,
    page: str,
    conditions: set[str] | None = None,
) -> tuple[Button, ...]:
    """取出指定页面内条件已满足的按钮。

    `conditions` 为 `None` 时只按页面筛选，供不区分条件的玩法使用。
    """

    if conditions is None:
        return tuple(button for button in buttons if button["页面"] == page)
    return tuple(
        button
        for button in buttons
        if button["页面"] == page
        and (not button["条件"] or button["条件"] in conditions)
    )


def project_dungeon_buttons(value: object, label: str) -> tuple[Button, ...]:
    """宗门两处（藏经阁 / 万珍殿）共用的按钮投影。

    统一投影与洞天按钮列，使用 project_unique_buttons 的唯一性与必填校验。
    """

    buttons = project_unique_buttons(value, label=label, keys=DUNGEON_BUTTON_KEYS)
    if any(button["条件"] not in {"", "有上一页", "有下一页"} for button in buttons):
        raise JsonDataError(f"{label}存在未知分页条件")
    return buttons


def validate_page_buttons(buttons: tuple[Button, ...], label: str) -> None:
    """按钮只许落在「开始 / 进度 / 总结」三页，且同一页面内编号唯一。"""

    if any(
        button["页面"] not in {"开始", "进度", "总结", "格式"} for button in buttons
    ):
        raise JsonDataError(f"{label }按钮使用了未知页面")
    identities = tuple((button["页面"], button["编号"]) for button in buttons)
    if len(identities) != len(set(identities)):
        raise JsonDataError(f"{label }同一页面的按钮编号不能重复")


def validate_craft_buttons(
    buttons: Sequence[Button],
    pages: AbstractSet[str],
    conditions: AbstractSet[str],
    label: str,
) -> None:
    """制作页按钮校验：页面白名单、必填、同页编号唯一、条件白名单。

    炼丹 / 炼器 / 炼阵三份制作页逐行相同，只有页面、条件集合与文案不同；
    zongmen_shengchan 的同名函数校验「设施 × 条件」笛卡尔积，语义不同，不并入。
    """

    if any(button["页面"] not in pages for button in buttons):
        raise JsonDataError(f"{label }按钮使用了未知页面")
    if any(
        not button["编号"] or not button["名称"] or not button["命令"]
        for button in buttons
    ):
        raise JsonDataError(f"{label }按钮编号,名称和命令不能为空")
    identities = tuple((button["页面"], button["编号"]) for button in buttons)
    if len(identities) != len(set(identities)):
        raise JsonDataError(f"{label }同一页面的按钮编号不能重复")
    used = {button["条件"] for button in buttons if button["条件"]}
    if used - conditions:
        raise JsonDataError(f"{label }按钮使用了未知条件")


def format_command(button: Button, variables: Mapping[str, object] | None) -> str:
    """按变量表展开按钮命令模板，缺少变量时指明具体名称。"""

    values = {str(key): str(value) for key, value in (variables or {}).items()}
    return button["命令"].format_map(values)


def build_actions(
    buttons: Sequence[Button],
    page: str,
    conditions: set[str] | None,
    variables: Mapping[str, object] | None,
    action_cls: type[_ActionT],
    error_label: str | None = None,
) -> tuple[_ActionT, ...]:
    """筛出页面内条件已满足的按钮，展开命令模板并构造该玩法的动作五元组。

    error_label 非空时把命令模板缺变量的 KeyError 包成该玩法的 RuntimeError
    （沿用炼丹 / 炼器 / 炼阵原有报错）；为空则原样抛出。
    """

    try:
        selected = select_buttons(buttons, page=page, conditions=conditions)
        return tuple(
            action_cls(
                button["编号"],
                button["名称"],
                format_command(button, variables),
                button["行为"],
                button["样式"],
            )
            for button in selected
        )
    except KeyError as exc:
        if error_label is None:
            raise
        raise RuntimeError(
            f"{error_label }按钮缺少模板变量:{exc .args [0 ]}"
        ) from exc


def split_quantity(parts: Sequence[str]) -> tuple[list[str], int]:
    """末尾的纯数字当数量；不写就是 1。"""

    words = [one for one in parts if one]
    if len(words) > 1 and words[-1].isdecimal():
        return words[:-1], int(words[-1])
    return words, 1


@dataclass(frozen=True)
class ParsedItem:
    item: str
    grade: str
    quantity: int


def parse_item_and_grade(parts: Sequence[str]) -> ParsedItem:

    """解成 (物品, 品级, 数量)。

    只接受 `<品级><物品> [数量]`；品级可以没有（物品名本身不写品级时）。
    """

    words, quantity = split_quantity(parts)
    if len(words) != 1:
        raise ItemRefError("格式:<品级><物品> [数量],例:玄品枯海锁元 3")
    ref = parse_item_ref(words[0])
    return ParsedItem(ref.item, ref.grade, quantity)


__all__ = [
    "BUTTON_KEYS",
    "CRAFT_PAGES",
    "BUTTON_KEYS_WITHOUT_CONDITION",
    "Button",
    "button_command",
    "build_actions",
    "POSITIONED_BUTTON_KEYS",
    "format_command",
    "BUTTON_BEHAVIORS",
    "project_buttons",
    "project_dungeon_buttons",
    "project_unique_buttons",
    "ItemRef",
    "format_item_ref",
    "ItemRefError",
    "parse_item_ref",
    "ParsedItem",
    "validate_page_buttons",
    "validate_craft_buttons",
    "require_mapping",
    "require_sequence",
    "select_buttons",
]
