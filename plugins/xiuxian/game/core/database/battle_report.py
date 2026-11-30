"""战报产出与仓储之间的写入契约。"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol


class BattleReportSink(Protocol):
    """战报的去处契约：核心服务只认它，不直接开非资产库。

    由 `BattleReportStore` 实现；三个产出战报的核心（切磋、探险、宗门战）都通过它登记。
    """

    def save(
        self,
        *,
        report_id: str,
        kind: str,
        participants: Sequence[str],
        finished_at: str,
        finished_timestamp: float,
        report_json: str,
    ) -> object: ...

    def load(self, report_id: str) -> object | None: ...
