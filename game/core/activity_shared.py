"""活动服务共用的参与用户与时间解析。

只放探险/采集/闭关三个活动服务都会用、且语义相同的两件小事；
先天灵宝载荷归 core.innate_treasure，数组校验归 core.data，展示文案归 features。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import TypeVar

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
