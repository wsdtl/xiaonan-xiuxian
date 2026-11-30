"""宗门万珍殿与炼制贡献的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from plugins.xiuxian.game.core.database import SharedEntityMutation, StateMutation


class SectAssetError(RuntimeError):
    """宗门公共资产无法完成当前操作。"""

    def __init__(
        self, detail: str = "", *, reason: str = "", available: int = 0, required: int = 0,
    ) -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.available = available
        self.required = required


class SectAssetConflictError(SectAssetError):
    """宗门或相关资产在事务期间已经变化。"""


@dataclass(frozen=True)
class SectAssetStatus:
    initialized: bool
    product_categories: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class TransferRequest:
    user: str
    request: str
    spec: Mapping[str, object]
    action: str
    category: str
    content_id: str
    grade_or_key: str
    quantity: int
    target: str


@dataclass(frozen=True)
class CraftAssetRequest:
    game_user_id: str
    sect_id: str
    spirit_stones: int
    materials: Sequence[object]
    product: SectProductGain


@dataclass(frozen=True)
class DonateProductRequest:
    game_user_id: str
    request_id: str
    category: str
    content_id: str
    grade_or_key: str = ""
    quantity: int = 1
    request_spec: Mapping[str, object] | None = None


@dataclass(frozen=True)
class GrantProductRequest:
    game_user_id: str
    request_id: str
    target_user_id: str
    entry_key: str
    quantity: int = 1
    action: str = "发放"
    request_spec: Mapping[str, object] | None = None


@dataclass(frozen=True, kw_only=True)
class ChangeEntryRequest:
    entity_type: str
    sect_id: str
    name: str
    category: str
    content_id: str
    grade_id: str
    quantity_delta: int
    materials: tuple[tuple[str, int], ...] = ()
    instance_key: str = ""
    treasure_id: str = ""
    modifiers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ContributionBoostPlan:
    contribution: int
    treasure: ContributionTreasure | None
    guard: StateMutation


@dataclass(frozen=True)
class ProductTakePlan:
    """从个人持有取出万珍殿成品时的完整计划。"""

    mutation: StateMutation
    content_id: str
    grade_id: str
    materials: tuple[tuple[str, int], ...]
    instance_key: str
    treasure_id: str
    modifiers: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class SectAssetEntry:
    entry_key: str
    category: str
    content_id: str
    name: str
    grade_id: str
    grade_name: str
    quantity: int
    materials: tuple[tuple[str, int], ...] = ()
    #: 带先天灵宝的阵法是独立实例：灵宝编号与效果必须跟着条目走，否则发放回去就丢了加成。
    treasure_id: str = ""
    modifiers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class SectAssetVault:
    sect_id: str
    name: str
    spirit_stones: int
    entries: tuple[SectAssetEntry, ...]


@dataclass(frozen=True)
class SectAssetTransfer:
    vault: str
    action: str
    entry: SectAssetEntry
    replayed: bool
    target_user_id: str = ""
    target_name: str = ""


@dataclass(frozen=True)
class SectProductGain:
    category: str
    content_id: str
    grade_id: str = ""
    quantity: int = 1
    materials: tuple[tuple[str, int], ...] = ()
    instance_key: str = ""


@dataclass(frozen=True)
class ContributionTreasure:
    treasure_id: str
    name: str
    authority: str
    contribution_before: int | None = None
    contribution_after: int | None = None
    historical_summary: str = ""


@dataclass(frozen=True)
class SectCraftAssetPlan:
    operations: tuple[object, ...]
    product_entry: SectAssetEntry | None
    contribution: int
    treasure_activation: ContributionTreasure | None
    spirit_stones_before: int
    spirit_stones_after: int


@dataclass(frozen=True)
class SectFormationConsumptionPlan:
    entry: SectAssetEntry
    operation: SharedEntityMutation


__all__ = [
    "SectAssetConflictError",
    "SectAssetEntry",
    "SectAssetError",
    "SectAssetStatus",
    "SectAssetTransfer",
    "SectAssetVault",
    "SectCraftAssetPlan",
    "SectFormationConsumptionPlan",
    "SectProductGain",
    "ProductTakePlan",
    "ContributionBoostPlan",
    "ChangeEntryRequest",
    "TransferRequest",
]
