"""宗门万珍殿玩法的稳定结果。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from plugins.xiuxian.game.core.innate_treasure import InnateTreasureEffect
from plugins.xiuxian.game.core.sect_assets import SectAssetEntry


class WanzhenFeatureError(RuntimeError):
    """当前玩家无法完成万珍殿操作。"""

    def __init__(self, detail: str = "", *, reason: str = "", kind: str = "") -> None:
        super().__init__(detail or reason or kind)
        self.reason = reason or kind


@dataclass(frozen=True)
class WanzhenCandidate:
    grade: str
    name: str
    treasure: str = ""


class WanzhenLookupError(WanzhenFeatureError):
    """查找失败及可供玩家补充输入的事实。"""

    def __init__(
        self,
        kind: Literal["丹药找不到", "条目说不清", "阵法找不到", "阵法说不清"],
        query: str,
        *,
        count: int = 0,
        candidates: tuple[WanzhenCandidate, ...] = (),
    ) -> None:
        super().__init__(kind)
        self.kind = kind
        self.query = query
        self.count = count
        self.candidates = candidates


@dataclass(frozen=True)
class WanzhenAction:
    action_id: str
    condition: str
    command: str
    behavior: str
    style: str


@dataclass(frozen=True)
class WanzhenPage:
    category: str
    page: int
    page_count: int
    total_entries: int
    entries: tuple[SectAssetEntry, ...]
    #: 条目上的先天灵宝编号 → 名字。渲染层只查这张表，不许自己去问服务（边界判据）。
    treasure_names: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class WanzhenOwnProduct:
    """玩家自己的一件成品：万珍殿只读台照着它拼「捐入」命令文本。"""

    category: str
    subcategory: str
    content_id: str
    entry_key: str
    grade_id: str
    quantity: int
    name: str
    treasure_id: str = ""
    treasure_name: str = ""
    treasure_effect: InnateTreasureEffect | None = None

@dataclass(frozen=True)
class WanzhenTransferResult:
    action: str
    entry: SectAssetEntry
    target_name: str = ""
    replayed: bool = False


WanzhenKind = Literal["transferred", "page"]


@dataclass(frozen=True)
class WanzhenEntry:
    """一次万珍殿根命令的结果；分支与参数合规由玩法判定。"""

    kind: WanzhenKind
    page: WanzhenPage | None = None
    transfer: WanzhenTransferResult | None = None


__all__ = [
    "WanzhenAction",
    "WanzhenCandidate",
    "WanzhenEntry",
    "WanzhenFeatureError",
    "WanzhenLookupError",
    "WanzhenOwnProduct",
    "WanzhenPage",
    "WanzhenTransferResult",
]
