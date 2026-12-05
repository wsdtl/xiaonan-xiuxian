"""战斗能力的统一声明。

双份设定：本注释 + 文档/架构/启动与组合根.md。
原子能力是唯一词汇表。
链只是运行方式；这里只描述一个能力自身是否可响应、怎么入链、
响应ID、代价/目标时点、次数和死亡处理。
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

SOURCES = frozenset({
    "功法", "真意", "武器", "器律", "兵势", "阵法", "战丹",
    "恢复丹", "环境", "血脉", "伤势", "灵兽", "敌人", "多人",
})
TYPES = ("固定加成", "主动", "应对", "应式")
EXTREMES = ("普通", "极")
#: 构筑节点 `类型` 字段的六合一枚举：类型轴 × 极轴正交展开。
#: `主动/应对/应式` 是类型轴，前缀 `极` 是极轴；`固定属性加成` 不在此列，
#: 它仍用 `能力` 字段（不属于「主动/应对/应式」类型轴）。
NODE_TYPES = ("主动", "应对", "应式", "极主动", "极应对", "极应式")
CHAIN_STRUCTURES = ("主动开链", "插入当前链", "另开链", "直接结算")
COST_TIMINGS = ("发动时", "结算时", "无")
TARGET_TIMINGS = ("发动时", "结算时", "无目标")
DEATH_HANDLINGS = ("已入链继续", "取消未结算", "不适用")


class CapabilityError(ValueError):
    """战斗能力声明非法。"""


@dataclass(frozen=True)
class CapabilityDeclaration:
    source: str
    type: str
    extreme: str
    self_respondable: bool
    chain_structure: str
    cost_timing: str
    target_timing: str
    death_handling: str
    response_id: int | None = None
    limits: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.source not in SOURCES:
            raise CapabilityError(f"未知来源:{self.source}")
        if self.type not in TYPES:
            raise CapabilityError(f"未知类型:{self.type}")
        if self.extreme not in EXTREMES:
            raise CapabilityError(f"极标记非法:{self.extreme}")
        if not isinstance(self.self_respondable, bool):
            raise CapabilityError("自身可响应必须是布尔")
        if self.chain_structure not in CHAIN_STRUCTURES:
            raise CapabilityError(f"结算结构非法:{self.chain_structure}")
        if self.cost_timing not in COST_TIMINGS:
            raise CapabilityError(f"代价时点非法:{self.cost_timing}")
        if self.target_timing not in TARGET_TIMINGS:
            raise CapabilityError(f"目标时点非法:{self.target_timing}")
        if self.death_handling not in DEATH_HANDLINGS:
            raise CapabilityError(f"死亡处理非法:{self.death_handling}")
        if self.response_id is not None:
            if not isinstance(self.response_id, int) or isinstance(self.response_id, bool):
                raise CapabilityError("响应ID必须是整数")
            if not 1 <= self.response_id <= 99999:
                raise CapabilityError(f"响应ID越界:{self.response_id}")
        if self.self_respondable and self.response_id is None:
            raise CapabilityError("自身可响应的能力必须有响应ID")
        for key, value in self.limits.items():
            if key not in ("每链", "每回合", "每场"):
                raise CapabilityError(f"次数字段非法:{key}")
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise CapabilityError(f"次数必须是正整数:{key}")
        self._type_rules()

    def _type_rules(self) -> None:
        normal = self.extreme == "普通"
        if self.type == "固定加成":
            if self.chain_structure != "直接结算" or self.self_respondable:
                raise CapabilityError("固定加成必须直接结算且不可自身响应")
        elif self.type == "主动":
            expected = "主动开链" if normal else "直接结算"
            if self.chain_structure != expected:
                raise CapabilityError(f"{self.extreme}主动必须{expected}")
            if self.self_respondable != normal:
                raise CapabilityError(f"{self.extreme}主动自身可响应标记错误")
        elif self.type == "应对":
            expected = "另开链" if normal else "直接结算"
            if self.chain_structure != expected:
                raise CapabilityError(f"{self.extreme}应对必须{expected}")
            if self.self_respondable != normal:
                raise CapabilityError(f"{self.extreme}应对自身可响应标记错误")
        elif self.type == "应式":
            if self.chain_structure != "插入当前链":
                raise CapabilityError("应式必须插入当前链")
            if not self.self_respondable:
                raise CapabilityError("应式必须自身可响应")


def split_node_type(value: str) -> tuple[str, str]:
    """把节点 `类型` 六合一枚举拆成 (类型轴, 极轴)。

    ``极主动`` → ``("主动", "极")``；``应对`` → ``("应对", "普通")``。
    非节点类型（如 ``固定属性加成`` 不在此列）直接原样返回、极轴按普通。
    """

    text = str(value or "")
    if text.startswith("极") and text[1:] in ("主动", "应对", "应式"):
        return text[1:], "极"
    return text, "普通"


def is_active_node_type(value: str) -> bool:
    """节点类型是不是「主动」（含极主动）。"""

    return str(value or "") in ("主动", "极主动")


def is_reactive_node_type(value: str) -> bool:
    """节点类型是不是「应对/应式」（含极版）。"""

    return str(value or "") in ("应对", "极应对", "应式", "极应式")


def parse_capability(value: Mapping[str, object]) -> CapabilityDeclaration:
    if not isinstance(value, Mapping):
        raise CapabilityError("能力声明必须是对象")
    chain = value.get("入链")
    if not isinstance(chain, Mapping):
        raise CapabilityError("缺少入链对象")
    limits = value.get("次数") or {}
    if not isinstance(limits, Mapping):
        raise CapabilityError("次数必须是对象")
    return CapabilityDeclaration(
        source=str(value.get("来源") or ""),
        type=str(value.get("类型") or ""),
        extreme=str(value.get("极") or "普通"),
        self_respondable=bool(chain.get("自身可响应")),
        chain_structure=str(chain.get("结算结构") or ""),
        response_id=value.get("响应ID"),
        cost_timing=str(value.get("代价时点") or ""),
        target_timing=str(value.get("目标时点") or ""),
        limits={str(k): int(v) for k, v in limits.items()},
        death_handling=str(value.get("死亡处理") or ""),
    )
