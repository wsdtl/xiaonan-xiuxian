"""活动服务共用的保留契约、参与用户校验与时间解析。

只放多个服务都会用、且语义由参数显式声明的共用工具：参与者校验、UTC 归一（`utc`）、
ISO 时间解析（`parse_time`）。先天灵宝载荷归 core.innate_treasure，数组校验归 core.data，
展示文案归 features。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TypeVar

ErrorT = TypeVar("ErrorT", bound=Exception)


@dataclass(frozen=True)
class ActivityRetention:
    """活动所属记录、最近指针和存档引用字段。"""

    record_types: tuple[str, ...]
    latest_keys: tuple[tuple[str, str], ...]
    reference_field: str
    child_record_types: tuple[str, ...] = ()

    def session_id(self, record_type: str, state_key: str) -> str:
        return state_key.partition(":")[0] if record_type in self.child_record_types else state_key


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


def utc(
    value: object,
    *,
    label: str = "时间",
    naive: str = "reject",
    error: type[Exception] = ValueError,
    code: str | None = None,
) -> datetime:
    """把时间统一成 UTC；`naive=` 显式声明无时区输入属哪一族，两族不得互相吸收。

    - `"reject"`：无时区即错误，抛 `error(code or f"{label}必须包含时区")`；
    - `"assume"`：无时区按 UTC 处理；
    - `"from_iso"`：非 `datetime` 先按 ISO 文本解析，无时区仍按 UTC 处理。

    `value=None` 表示“取当前时间”；`"from_iso"` 除外：那条时间来自存档，缺字段沿用
    原来的解析失败。`code=` 供沿用自定义错误码（托管用 `transaction_invalid`）时替代文案。
    """
    if naive not in ("reject", "assume", "from_iso"):
        raise ValueError("naive 只能是 reject/assume/from_iso")
    if naive == "from_iso" and not isinstance(value, datetime):
        current = datetime.fromisoformat(str(value))
    elif value is None:
        current = datetime.now(timezone.utc)
    else:
        current = value
    if current.tzinfo is None:
        if naive == "reject":
            raise error(code or f"{label}必须包含时区")
        return current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


def parse_time(
    value: object,
    label: str,
    text: Callable[[object, str], str],
    error: type[ErrorT],
    *,
    code: str | None = None,
) -> datetime:
    """解析存档里的 ISO 文本并按 UTC 归一；`code=` 供沿用自定义错误码。"""
    try:
        parsed = datetime.fromisoformat(text(value, label))
    except ValueError as exc:
        raise error(code or f"{label}不是合法时间") from exc
    return utc(parsed, label=label, naive="reject", error=error, code=code)
