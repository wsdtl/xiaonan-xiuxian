"""查看正式编号实体的公共结果。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from plugins.xiuxian.game.core.bloodline import Bloodline
from plugins.xiuxian.game.core.item_catalog import ItemDetail, ItemSummary


class ItemGradeQueryError(ValueError):
    """查询品级不适用于所选实体。"""

    def __init__(
        self, reason: Literal["无品级", "未登记品级"], detail: ItemDetail, grade: str,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail
        self.grade = grade


@dataclass(frozen=True)
class HeldGrade:
    """执行者手里那份实例的品级。

    品级是**实例级**事实（`编号.json` 的「编号不承载品级」），实体本身没有品级，
    所以查看页要显示品级，只能看执行者自己持有的是哪一份。
    """

    grade_id: str
    name: str
    multiplier: float
    quantity: int = 1


@dataclass(frozen=True)
class FormationStats:
    capacity: float
    impact: float
    nodes: int
    transmission: float


@dataclass(frozen=True)
class GradePreview:
    """同一件实体在某个品级下的展示快照；字段与规则正文都按该品级算过。"""

    grade_id: str
    name: str
    multiplier: float
    quantity: int = 0
    fields: Mapping[str, object] = field(default_factory=dict)
    listener_text: tuple[str, ...] = ()
    formation_stats: FormationStats | None = None
    card_text: tuple[str, ...] = ()
    recovery_percentages: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class EnvironmentStage:
    name: str
    threshold: float
    entry_text: tuple[str, ...]
    listener_text: tuple[str, ...]


@dataclass(frozen=True)
class ItemInspectionResult:
    query: str
    detail: ItemDetail | None = None
    candidates: tuple[ItemSummary, ...] = ()
    related_details: tuple[ItemDetail, ...] = ()
    #: 武器的查看文本（攻魂系数 / 常驻 / 兵势），已由战斗核心渲染好。
    weapon: Mapping[str, object] | None = None
    #: 执行者持有该编号的品级（可能多份不同品级）；空表示没持有。
    held_grades: tuple[HeldGrade, ...] = ()
    #: 按品级算好的展示快照；丹药/构筑/阵法用它出逐品级文本。
    grade_previews: tuple[GradePreview, ...] = ()
    #: 器律的独立展示（器阶名, 卡面正文）；器律走器阶体系、无品级，不套品级循环。
    law: tuple[str, tuple[str, ...]] | None = None
    #: 特殊丹药的使用地点（来自 物品/规则/使用.json）；空表示无地点门槛。
    use_location: str = ""
    #: 特殊丹药的用途名（同一地点可能有多条命令，如生育、求子）。
    use_purposes: tuple[str, ...] = ()
    #: 伤势属性中以百分点表示的名称，基础属性使用点数。
    injury_percent_attributes: frozenset[str] = frozenset()
    bloodline: Bloodline | None = None
    awakening_tiers: tuple[tuple[Decimal, Decimal, Decimal], ...] = ()
    environment_stages: tuple[EnvironmentStage, ...] = ()


@dataclass(frozen=True)
class BaikeEntry:
    """百科总表里的一条：编号、名称与来源标签。"""

    entity_id: str
    name: str
    source: str
    #: 站内图片路径（static/…）；没有图的条目留空。
    picture: str = ""
    #: 同前缀内的再分组标签（器律按器阶分、其余留空）。
    group: str = ""


@dataclass(frozen=True)
class BaikePrefixRow:
    """登记表里的一行前缀：主体、类别与该前缀下的实际条数。"""

    prefix: str
    subject: str
    category: str
    count: int


@dataclass(frozen=True)
class BaikeCatalog:
    """百科总表：全部条目 + 按登记表数出来的前缀行。"""

    entries: tuple[BaikeEntry, ...]
    prefix_rows: tuple[BaikePrefixRow, ...]


@dataclass(frozen=True)
class BaikeReference:
    """实体字段里指向另一条实体的编号式引用。"""

    field: str
    entity_id: str
    name: str


@dataclass(frozen=True)
class BaikeDetail:
    """单条实体的详情：名称、来源、原始字段与引用图。"""

    entity_id: str
    name: str
    source: str
    number_category: str
    fields: Mapping[str, object]
    references: tuple[BaikeReference, ...] = ()


__all__ = [
    "BaikeCatalog",
    "BaikeDetail",
    "BaikeEntry",
    "BaikePrefixRow",
    "BaikeReference",
    "GradePreview",
    "HeldGrade",
    "ItemGradeQueryError",
    "ItemInspectionResult",
    "ItemDetail",
]
