"""探险结算文本判据的共享导入与样本。"""
from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from game.core.exploration import ExplorationSettlement
from game.cmd.行动.探险.reply import settlement_summary


def _settlement() -> ExplorationSettlement:
    return ExplorationSettlement(
        session_id="session",
        location_name="溪隐台",
        battle_count=6,
        defeated_enemies=6,
        participant_count=1,
        total_spirit_stones=0,
        total_item_quantity=0,
        users=(),
        settled_at=datetime.now(UTC),
        replayed=False,
        total_battles=6,
        early=False,
    )
