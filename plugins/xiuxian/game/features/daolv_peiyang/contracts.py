"""道侣培养玩法的稳定请求与结果。"""

from __future__ import annotations

from dataclasses import dataclass

from plugins.xiuxian.game.core.companion import (
    CompanionBreakthroughPreview,
    CompanionDefinition,
    CompanionInstance,
)


class CompanionCultivationFeatureError(ValueError):
    """当前同行道侣不能完成培养请求。"""

    def __init__(self, detail: str, *, code: str = "") -> None:
        super().__init__(detail)
        self.code = code


class CompanionCultivationConflictError(RuntimeError):
    """道侣培养期间同行事实或实例已经变化。"""

    def __init__(self, detail: str, *, code: str = "") -> None:
        super().__init__(detail)
        self.code = code


@dataclass(frozen=True)
class CompanionBreakthroughCandidate:
    """一颗候选突破丹：编号是句柄、名称只作显示，永久属性照数据原样带出。"""

    medicine_id: str
    name: str
    permanent: tuple[tuple[str, int | float], ...] = ()


@dataclass(frozen=True)
class CompanionBreakthroughOffer:
    """「道侣能不能突破、下一境界是什么、有哪些丹可用」——与人物培养同一套形状。"""

    preview: CompanionBreakthroughPreview
    candidates: tuple[CompanionBreakthroughCandidate, ...] = ()


@dataclass(frozen=True)
class CompanionCultivationSlot:
    content_id: str
    name: str
    grade_id: str
    grade_name: str


@dataclass(frozen=True)
class CompanionLawSlot:
    slot: int
    content_id: str
    name: str


@dataclass(frozen=True)
class CompanionCultivationView:
    definition: CompanionDefinition
    instance: CompanionInstance
    realm_name: str
    weapon_stage: str
    open_law_slots: int
    cultivation_slots: tuple[tuple[str, tuple[CompanionCultivationSlot, ...]], ...]
    weapon_law_slots: tuple[CompanionLawSlot, ...]
    next_experience: int
    weapon_next_experience: int
    #: 突破预览与候选丹药；没有下一境界时也在，用 `preview.reason` 说话。
    breakthrough: CompanionBreakthroughOffer | None = None


@dataclass(frozen=True)
class CompanionBreakthroughRequest:
    game_user_id: str
    request_id: str
    medicine: str = ""


@dataclass(frozen=True)
class CompanionLawRequest:
    game_user_id: str
    request_id: str
    law: str
    slot: int


@dataclass(frozen=True)
class CompanionBreakthroughResult:
    view: CompanionCultivationView
    #: 无丹突破时名称与品级均为空文本。
    medicine_name: str
    #: 消耗的那份丹药的品级。品级是实例级事实，消耗的是具体哪一品必须露出来。
    medicine_grade: str
    replayed: bool
    #: 原事务事实；view 是当前同行面板。
    companion_id: str
    companion_name: str
    realm_name: str


@dataclass(frozen=True)
class CompanionLawResult:
    #: 当前同行面板，独立于原事务目标。
    view: CompanionCultivationView
    law_name: str
    slot: int
    replayed: bool
    companion_id: str
    companion_name: str


__all__ = [
    "CompanionBreakthroughCandidate",
    "CompanionBreakthroughOffer",
    "CompanionBreakthroughRequest",
    "CompanionBreakthroughResult",
    "CompanionCultivationConflictError",
    "CompanionCultivationFeatureError",
    "CompanionCultivationView",
    "CompanionLawRequest",
    "CompanionLawResult",
]
