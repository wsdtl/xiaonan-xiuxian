"""战报页面数据供应：按编号读取临时战报库，现算整场动画与文本载荷。

临时库保存原始战报，页面不缓存、不保存展示包。过期或清理后没有永久副本回退；
资产、三资源与伤势到账事实由正式玩法结算提供。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from plugins.xiuxian.game.core.combat import CombatService
from plugins.xiuxian.game.core.data import JsonDataService, positive_int
from plugins.xiuxian.game.core.database import (
    BattleReportExpiredError,
    BattleReportRow,
    BattleReportSummary,
)
from plugins.xiuxian.game.core.exploration import ExplorationService
from plugins.xiuxian.game.core.duel import DuelService
from plugins.xiuxian.game.core.sect_war import SectWarService
from ...core.service_base import InitializedService


class BattleReportLog(Protocol):
    """非资产战报库的**读**契约（由 `game/core/database/battle_report_store.py` 实现）。

    read_detail 读取详情并区分过期记录，active_summaries 只读取列表字段。
    """

    def read_detail(self, report_id: str) -> BattleReportRow | None: ...

    def active_summaries(self, participant: str) -> list[BattleReportSummary]: ...


@dataclass(frozen=True)
class MyReport:
    """列表里的一条战报：只够画一行，不带整份本体。"""

    report_id: str
    kind: str
    finished_at: str
    finished_timestamp: float
    participants: tuple[str, ...]


@dataclass(frozen=True)
class MyReportSections:
    """`战报` 一张卡的三栏；每栏上限来自正式展示数据。"""

    personal: tuple[MyReport, ...] = ()
    team: tuple[MyReport, ...] = ()
    sect: tuple[MyReport, ...] = ()


class BattleReportViewError(ValueError):
    """战报读取请求或保存的内容无法生成画面。"""

    def __init__(self, reason: str) -> None:
        super().__init__(
            "战报页面玩法微服务尚未初始化",
            "战报页面玩法微服务已经初始化",
        )
        self.reason = reason


class BattleReportFeature(InitializedService):
    """按战报编号供应页面要的那一份画面。"""

    def __init__(
        self,
        combat: CombatService,
        battle_log: BattleReportLog,
        data: JsonDataService,
        exploration: ExplorationService,
        duel: DuelService,
        sect_war: SectWarService,
    ) -> None:
        super().__init__(
            "战报页面玩法微服务尚未初始化",
            "战报页面玩法微服务已经初始化",
        )
        self._combat = combat
        self._battle_log = battle_log
        self._exploration = exploration
        self._duel = duel
        self._sect_war = sect_war
        self._section_limit = positive_int(
            data.dataset("我的战报列表规则")["列表"].get("每类上限"), "我的战报每类上限",
        )
        self._initialized = False

    @property
    def section_limit(self) -> int:
        return self._section_limit

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._combat.status().initialized:
            raise RuntimeError("战斗核心必须先于战报页面玩法启动")
        self._initialized = True

    async def my_report_sections(self, participant: str) -> MyReportSections:
        """按 `战报` 的三栏取最近未过期记录，每栏上限来自正式展示数据。"""

        self._require_initialized()
        name = str(participant or "").strip()
        if not name:
            return MyReportSections()
        personal: list[MyReport] = []
        team: list[MyReport] = []
        sect: list[MyReport] = []
        limit = self._section_limit
        for row in self._battle_log.active_summaries(name):
            entry = _report_entry(row)
            if entry.kind == "宗门战":
                section = sect
            elif entry.kind == "切磋":
                section = personal if len(entry.participants) <= 2 else team
            elif entry.kind in ("探险", "周本"):
                section = personal if len(entry.participants) <= 1 else team
            else:
                continue
            if len(section) >= limit:
                continue
            participant = entry.participants[0] if entry.participants else ""
            if not await self._available(entry.kind, entry.report_id, participant):
                continue
            section.append(entry)
            if len(personal) == len(team) == len(sect) == limit:
                break
        return MyReportSections(tuple(personal), tuple(team), tuple(sect))

    async def view(
        self,
        report_id: str,
        *,
        part: str = "animation",
    ) -> dict[str, Any] | None:
        """按编号现算整场战报；编号不存在或那场仗还没打完时返回 `None`。

        页面只有 `animation` 一份载荷，文本模式也从它组装；每次都重算，不读上一次结果。
        """

        self._require_initialized()
        if part != "animation":
            raise BattleReportViewError("画面无效")
        key = str(report_id or "").strip()
        if not key:
            return None
        report = await self._stored(key)
        if report is None:
            return None
        try:
            return self._combat.build_report_animation(report)
        except ValueError as exc:
            raise BattleReportViewError("内容损坏") from exc

    async def _stored(self, key: str) -> Mapping[str, object] | None:
        """按**战报编号**从非资产库取战报。

        战报是非资产数据：按编号存在非资产库（`log_battle_reports`），与谁发起、存在谁名下
        都无关。过期与不存在分别说话——过期直接报错，不存在回 None（页面说 404）。
        """

        try:
            row = self._battle_log.read_detail(key)
            if row is None:
                return None
            if not await self._available(row.kind, key, row.participants.partition("\n")[0]):
                return None
            payload = json.loads(row.report_json)
        except BattleReportExpiredError as exc:
            raise BattleReportViewError("已过期") from exc
        except (ValueError, RecursionError) as exc:
            raise BattleReportViewError("内容损坏") from exc
        report = payload.get("战报") if isinstance(payload, Mapping) else None
        if not isinstance(report, Mapping):
            raise BattleReportViewError("内容损坏")
        return report

    async def _available(self, kind: str, report_id: str, participant: str) -> bool:
        if kind == "切磋":
            return await self._duel.report_is_committed(report_id)
        if kind == "宗门战":
            return await self._sect_war.report_is_committed(report_id)
        if kind == "探险":
            return await self._exploration.report_is_unlocked(participant, report_id)
        return True


def _report_entry(row: BattleReportSummary) -> MyReport:
    return MyReport(
        row.report_id, row.kind, row.finished_at, row.finished_timestamp,
        tuple(part for part in row.participants.splitlines() if part),
    )


__all__ = ["BattleReportFeature", "BattleReportViewError", "MyReport", "MyReportSections"]
