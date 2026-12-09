"""字段取值校验：服务从 `Mapping` 里取出一个字段时，顺手确认它的形状。

字段契约（`schema.py`）管的是「整份文档合不合已声明的形状」；本模块管的是另一件更小的
事：运行期取一个字段，确认它是正整数 / 非负整数 / 对象 / 非空文本 / 严格文本 / 布尔 /
数值 / 数组。

之所以单独立一层：这些判定以前在每个服务里各抄一份。严格口径量下来，前四个是
`positive_int` 41 处、`mapping` 33 处、`nonempty_text` 23 处、`nonnegative_int` 19 处，
后四个是 `strict_text` 11 处、`boolean` 8 处、`number` 6 处、`sequence` 5 处，
彼此只差「抛哪个异常」。判定本身抄上百遍，等于修好一处不会传给另外几十处——
例如 `bool` 是 `int` 的子类、必须先排除，这一条就抄了 57 遍。

**两个文本校验器不是重复，别合并**：`strict_text` 要求本来就是 `str`，
`nonempty_text` 会先 `str(value or "")` 再判空。调用哪个取决于该字段允许不允许代转。

域错误仍由调用方决定：`error=` 传自己服务的异常类型，命令层捕获的就还是各服务的错误。
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from collections.abc import Mapping, Sequence
from typing import Any
from types import MappingProxyType

from .contracts import JsonDataError


def positive_int(
    value: object, label: str, error: type[Exception] = JsonDataError
) -> int:
    """取正整数。`bool` 是 `int` 的子类，必须显式排除。"""

    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise error(f"{label }必须是正整数")
    return value


def nonnegative_int(
    value: object, label: str, error: type[Exception] = JsonDataError
) -> int:
    """取非负整数。同样要排除 `bool`。"""

    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise error(f"{label }必须是非负整数")
    return value


def require_mapping(
    value: object, label: str, error: type[Exception] = JsonDataError
) -> Mapping[str, Any]:
    """取对象。"""

    if not isinstance(value, Mapping):
        raise error(f"{label }必须是对象")
    return value


def nonempty_text(
    value: object, label: str, error: type[Exception] = JsonDataError
) -> str:
    """取非空文本：先转成字符串再去空白，空则报错。"""

    result = str(value or "").strip()
    if not result:
        raise error(f"{label }不能为空")
    return result


def strict_text(
    value: object, label: str, error: type[Exception] = JsonDataError
) -> str:
    """取非空文本，但本来就要求是 `str`：不代做类型转换。"""

    if not isinstance(value, str) or not value.strip():
        raise error(f"{label }必须是非空文本")
    return value.strip()


def boolean(value: object, label: str, error: type[Exception] = JsonDataError) -> bool:
    """取布尔值。`1` / `0` 不是布尔，不代转。"""

    if not isinstance(value, bool):
        raise error(f"{label }必须是布尔值")
    return value


def number(
    value: object,
    label: str,
    error: type[Exception] = JsonDataError,
    *,
    preserve: bool = False,
) -> int | float:
    """取数值（`int` 或 `float`），默认返回 `float`；`preserve=True` 保留原类型。

    `bool` 是 `int` 的子类，要排除。存档数值用 `preserve=True`：转成 `float`
    会把整数写成 `260.0`。
    """

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise error(f"{label }必须是数值")
    return value if preserve else float(value)


def positive_number(
    value: object, label: str, error: type[Exception] = JsonDataError
) -> float:
    """取正数，返回 `float`。`bool` 是 `int` 的子类，要排除。"""

    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise error(f"{label }必须是正数")
    return float(value)


def nonnegative_number(
    value: object, label: str, error: type[Exception] = JsonDataError
) -> float:
    """取非负数（允许 0），返回 `float`。`bool` 是 `int` 的子类，要排除。"""

    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise error(f"{label }必须是非负数")
    return float(value)


def clean_number(value: float) -> int | float:
    """全项目统一数值精度：整数落回 `int`，否则保留四位小数（万分之一）。

    这是唯一的数值归一化口径，`round_resource` 也归到这里。整数值落 `int`
    是为了存档里不出现 `1602.0` 这种带尾巴的浮点；非整数按十进制四舍五入
    到四位小数，消除 `533.7799999999999` 这类二进制累加尾巴。
    """

    rounded = float(Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
    return int(rounded) if rounded.is_integer() else rounded


def scale_number(value: int | float, multiplier: float) -> int | float:
    """数值按品级「能力倍率」缩放并归一化，结算侧唯一缩放原子。

    品级能力倍率（进入战斗侧即「品级倍率」）对效果数值统一逐字段缩放；
    各处结算服务此前各自写 `clean_number(float(v) * multiplier)` 或裸
    `float(v) * multiplier`，口径不一（有的归一、有的保留浮点）。收口到
    这一处：乘完倍率后按 `clean_number` 归一，整数落回 `int`、否则四位小数。

    `bool` 是 `int` 子类，调用方须先排除再传进来，本函数不再判断类型。
    """

    return clean_number(float(value) * multiplier)


def scale_map(
    values: Mapping[str, int | float], multiplier: float
) -> dict[str, int | float]:
    """把「属性/永久属性」这类 `{名称: 数值}` 映射逐个按倍率缩放。

    结算侧散落的 `{name: float(v) * multiplier}` 统一到这里，避免各服务
    各自内联乘法。返回新 `dict`，不改入参。
    """

    return {str(name): scale_number(value, multiplier) for name, value in values.items()}


def fixed_attribute_bonus(
    abilities: Sequence[object], multiplier: float
) -> dict[str, float]:
    """从一组能力节点里抽出「固定属性加成」，逐项乘倍率后累加返回。

    功法卡（`效果` 数组）与血脉（`abilities` 数组）都要做同一件事：遍历节点、
    挑出 `能力 == 固定属性加成` 的、把 `属性` 表逐项乘倍率累加。这层「多行解析 +
    带分支」的循环此前散在角色 / 道侣 / 敌人 / 周本 Boss / 血脉 / 战报六处，口径
    只在「倍率从哪来」上不同，解析本体完全一致。收口到这一处：倍率由调用方算好
    传入（品级能力倍率，或 1.0 表示不缩放），本函数只负责解析与累加。

    返回新 `dict`，不改入参；同一序列内同名属性累加。非 `Mapping` 节点跳过。
    """

    result: dict[str, float] = {}
    for ability in abilities:
        if not isinstance(ability, Mapping):
            continue
        if ability.get("能力") != "固定属性加成":
            continue
        for name, value in dict(ability.get("属性") or {}).items():
            result[str(name)] = result.get(str(name), 0.0) + float(value) * multiplier
    return result


def add_numbers(
    source: Mapping[str, int | float], additions: Mapping[str, int | float]
) -> dict[str, int | float]:
    """把两份「属性」映射逐项相加，和值按 `clean_number` 归一。

    角色与道侣各有一份 `_add_numbers`，逐字同构（复制 source 再逐项累加、
    和值整数落回 `int` 否则四位小数），收口到这一处。返回新 `dict`，不改入参；
    缺省按 0 参与相加。source 里的值是否已经保证是数值由调用方决定——角色侧
    还多一层域校验（抛 `CharacterStateError`），那层留在角色服务，不搬进来。
    """

    result = dict(source)
    for name, raw in additions.items():
        before = result.get(str(name), 0)
        result[str(name)] = clean_number(float(before) + float(raw))
    return result


def ratio(
    value: object, label: str, error: type[Exception] = JsonDataError
) -> float:
    """取 0 至 1 之间的比例，返回 `float`。"""

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not 0 <= value <= 1
    ):
        raise error(f"{label }必须在0至1之间")
    return float(value)


def five_elements(
    value: object,
    expected: Sequence[str],
    label: str,
    *,
    error: type[Exception] = JsonDataError,
) -> dict[str, float]:
    """取五行根性：键集必须刚好齐、每项 0~100 且总和 100。"""

    if not isinstance(value, Mapping):
        raise error(f"{label }.五行根性必须是对象")
    if set(value) != set(expected):
        raise error(f"{label }.五行根性必须完整包含" + "".join(expected))
    result = {str(key): float(raw) for key, raw in value.items()}
    if (
        any(raw < 0 or raw > 100 for raw in result.values())
        or abs(sum(result.values()) - 100) > 1e-6
    ):
        raise error(f"{label }.五行根性每项须在0到100且总和为100")
    return result


def sequence(
    value: object,
    label: str,
    error: type[Exception] = JsonDataError,
    *,
    allow_empty: bool = True,
) -> tuple[Any, ...]:
    """取数组，返回 `tuple`。字符串与字节串不算数组。"""

    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise error(f"{label }必须是数组")
    result = tuple(value)
    if not result and not allow_empty:
        raise error(f"{label }不能为空")
    return result


def speech(value: object, label: str) -> Mapping[str, str]:
    """取五段讲稿：总览／审材／齐备／不足／完成，键集必须刚好齐、值必须是非空文本。"""

    if not isinstance(value, Mapping):
        raise JsonDataError(f"{label }必须是对象")
    expected = {"总览", "审材", "齐备", "不足", "完成"}
    if set(value) != expected:
        sep = chr(39) + chr(12289) + chr(39)
        raise JsonDataError(f"{label }必须完整包含:{sep .join (sorted (expected ))}")
    return MappingProxyType(
        {key: nonempty_text(value[key], f"{label }.{key }") for key in expected}
    )


def normalize_key(value: object) -> str:
    """把名字折叠成查找键：去所有空白 + 统一小写。

    资产 / 道侣 / 物品目录三处各自抄了一份 `_normalize`，逐字同构（
    `"".join(str(value or "").split()).casefold()`），用来给「按名字找实体」建索引。
    收口到这一处，三处调用统一从这里拿。
    """

    return "".join(str(value or "").split()).casefold()


def round_resource(value: float) -> int | float:
    """资源数值归一化：与全项目统一精度一致，四位小数（万分之一）十进制四舍五入。

    历史上有过「百分之一（0.01）」的资源专属精度，与 `clean_number` 的四位小数
    并存，导致同一份数据里资源量、比例值、存档值精度口径不一。现已统一为四位
    小数：本函数仅作「返回 `float`」的别名，与 `clean_number` 同口径。
    """
    rounded = float(Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
    return int(rounded) if rounded.is_integer() else rounded


def bounded_number(
    value: object, maximum: object, label: str, error: type[Exception] = JsonDataError
) -> int | float:
    """取一个夹在 [0, maximum] 里的数值；按资源精度四舍五入。"""

    raw = number(value, label, error)
    upper = number(maximum, f"{label }上限", error)
    bounded = min(max(0.0, float(raw)), max(0.0, float(upper)))
    return round_resource(bounded)


__all__ = [
    "add_numbers",
    "boolean",
    "bounded_number",
    "clean_number",
    "fixed_attribute_bonus",
    "five_elements",
    "nonempty_text",
    "nonnegative_int",
    "normalize_key",
    "number",
    "positive_int",
    "positive_number",
    "ratio",
    "require_mapping",
    "round_resource",
    "sequence",
    "speech",
    "strict_text",
]
