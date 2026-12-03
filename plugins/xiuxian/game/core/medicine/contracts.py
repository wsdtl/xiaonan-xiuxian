"""丹药核心微服务的稳定公共契约；寄存战丹载荷与恢复丹定义也在这里定义。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from plugins.xiuxian.game.core.data import require_mapping, strict_text


class MedicineError(RuntimeError):
    """丹药定义或效果不符合正式规则。"""


@dataclass(frozen=True)
class MedicineStatus:
    initialized: bool
    recovery_count: int
    battle_count: int
    special_count: int
    auto_medicine_default: bool
    auto_medicine_threshold: float


@dataclass(frozen=True)
class RecoveryMedicine:
    medicine_id: str
    name: str
    grade_id: str
    grade_name: str
    recovery_percentages: Mapping[str, float]
    grade_order: int


@dataclass(frozen=True)
class RecoveryMedicineStack:
    stack_key: str
    medicine_id: str
    name: str
    grade_id: str
    grade_name: str
    grade_order: int
    quantity: int
    recovery_percentages: Mapping[str, float]


@dataclass(frozen=True)
class PreparedBattleMedicine:
    medicine_id: str
    grade_id: str


@dataclass(frozen=True)
class BattleMedicine:
    medicine_id: str
    name: str
    grade_id: str
    grade_name: str
    listeners: tuple[Mapping[str, object], ...]
    prepared_status: dict[str, object]
    grade_order: int


@dataclass(frozen=True)
class BreakthroughMedicine:
    """一颗突破丹的只读摘要（给「可突破」清单用）。

    候选一律从丹药实体里扫出来（`效果.目标境界` 相等），**不写死任何编号**。
    """

    medicine_id: str
    name: str
    permanent: tuple[tuple[str, int | float], ...] = ()


def from_payload(
    value: object, label: str, error: type[Exception]
) -> PreparedBattleMedicine | None:
    """从状态里的「待战战丹」还原寄存结果；字段形状归丹药核心，异常类由调用方给。"""

    if value is None:
        return None
    row = require_mapping(value, label, error)
    if set(row) != {"编号", "品级"}:
        raise error(f"{label }字段不完整")
    return PreparedBattleMedicine(
        strict_text(row.get("编号"), f"{label }.编号", error),
        strict_text(row.get("品级"), f"{label }.品级", error),
    )


def to_payload(value: PreparedBattleMedicine | None) -> dict[str, str] | None:
    """把寄存战丹写回状态载荷；没有寄存时返回 None。"""

    if value is None:
        return None
    return {"编号": value.medicine_id, "品级": value.grade_id}


__all__ = [
    "BattleMedicine",
    "BreakthroughMedicine",
    "MedicineError",
    "MedicineStatus",
    "PreparedBattleMedicine",
    "RecoveryMedicine",
    "RecoveryMedicineStack",
    "from_payload",
    "to_payload",
]
