"""探险结算：有战报编号就给直接链接，历史仍走战报命令。"""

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


def test_settlement_lists_direct_report_links(services) -> None:
    feature = services.features.tanxian
    value = replace(
        _settlement(),
        battle_report_ids=("explore-session-01", "explore-session-02"),
    )
    message = settlement_summary(feature.copy(), feature, value)
    urls = [
        getattr(span, "url", "")
        for block in message.document.blocks
        for line in getattr(block, "lines", ())
        for span in line.content
        if getattr(span, "url", "")
    ]
    assert any("explore-session-01" in url for url in urls)
    assert any("explore-session-02" in url for url in urls)
