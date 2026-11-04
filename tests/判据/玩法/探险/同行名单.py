"""判据 迁移-001｜同行名单

域：玩法/探险
规则来源：当前代码行为与该领域测试
判什么：探险组队入口要把同行名单带进正式参战名单。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：同行名单规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio

from game.features.chuangjian_renwu.contracts import CreateCharacterRequest


def _create(services, uid: str, name: str) -> None:
    asyncio.run(
        services.features.chuangjian_renwu.create(
            CreateCharacterRequest(uid, "创建:" + uid, name, "男")
        )
    )


def test_team_exploration_starts_with_all_members(services) -> None:
    _create(services, "P:队甲", "队甲")
    _create(services, "P:队乙", "队乙")
    team = services.core.team
    asyncio.run(team.invite("P:队甲", "P:队乙", "队-邀请"))
    asyncio.run(team.accept("P:队乙", "队-接受"))
    entry = asyncio.run(
        services.features.tanxian.enter_bare("P:队甲", "队-探险")
    )
    assert entry.kind == "started"
    assert entry.started is not None
    assert entry.started.participant_count == 2

COVERS = (
    "game/features/chuangjian_renwu/",
)
ALWAYS = False
