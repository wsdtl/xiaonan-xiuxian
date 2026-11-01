"""活动服务共用的纯工具：参与用户、时间解析、先天灵宝事务载荷。

这些函数只做解析/校验，不持有状态；各活动服务传入自己的错误类型和文本读取器，
避免六份相同的载荷解析、三份相同的时间解析各自漂移。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from typing import TypeVar

from game.core.innate_treasure import InnateTreasureActivation

ErrorT = TypeVar("ErrorT", bound=Exception)


def participants(
    owner: str,
    values: tuple[str, ...],
    maximum: int,
    label: str,
    normalize: Callable[[str], str],
) -> tuple[str, ...]:
    normalized = tuple(normalize(value) for value in values) or (owner,)
    if normalized[0] != owner:
        raise ValueError("发起者必须位于参与用户首位")
    if len(normalized) != len(set(normalized)):
        raise ValueError("参与用户不能重复")
    if len(normalized) > maximum:
        raise ValueError(f"一次{label}最多{maximum}名用户")
    return normalized


def parse_time(
    value: object,
    label: str,
    text: Callable[[object, str], str],
    error: type[ErrorT],
) -> datetime:
    try:
        parsed = datetime.fromisoformat(text(value, label))
    except ValueError as exc:
        raise error(f"{label}不是合法时间") from exc
    if parsed.tzinfo is None:
        raise error(f"{label}必须包含时区")
    return parsed.astimezone(timezone.utc)


def payload_activation(
    value: object,
    label: str,
    mapping: Callable[[object, str], Mapping[str, object]],
    text: Callable[[object, str], str],
) -> InnateTreasureActivation | None:
    if value is None:
        return None
    raw = mapping(value, f"{label}.先天灵宝")
    return InnateTreasureActivation(
        text(raw.get("编号"), f"{label}.先天灵宝.编号"),
        text(raw.get("名称"), f"{label}.先天灵宝.名称"),
        text(raw.get("权柄"), f"{label}.先天灵宝.权柄"),
        text(raw.get("结果"), f"{label}.先天灵宝.结果"),
    )
