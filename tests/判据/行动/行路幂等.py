"""判据 迁移-041｜行路幂等

域：行动
规则来源：当前代码行为与该领域测试
判什么：行路请求重试回放，不重新规划、不撞已在此处。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：行路幂等规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.database.contracts import TransactionCommand
from game.core.player_state.contracts import StateTransitionCommand
from game.features.xinglu import TravelQueryError, TravelRequest


def test_travel_retry_replays_committed_move(services) -> None:
    user_id = "travel-replay"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                user_id, "create-travel-replay", "行路重试", "男", (0, 0), ""
            )
        )
    )
    request = TravelRequest(user_id, "travel-replay-1", "51 35")
    first = asyncio.run(services.features.xinglu.travel(request))
    assert first.replayed is False
    second = asyncio.run(services.features.xinglu.travel(request))
    assert second.replayed is True
    assert second.plan.destination.xy == first.plan.destination.xy


def test_travel_is_blocked_during_activity(services) -> None:
    user_id = "travel-locked"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                user_id, "create-travel-locked", "活动锁地点", "男", (0, 0), ""
            )
        )
    )
    plan = asyncio.run(
        services.core.player_state.plan_transition(
            StateTransitionCommand(user_id, "enter-activity", "行为", "520004", {})
        )
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                user_id, "enter-activity", "测试", (plan.mutation,), {}
            )
        )
    )
    with pytest.raises(TravelQueryError):
        asyncio.run(
            services.features.xinglu.travel(
                TravelRequest(user_id, "travel-locked-1", "51 35")
            )
        )

COVERS = (
    "game/core/character/",
    "game/core/database/",
    "game/core/player_state/",
    "game/features/xinglu/",
)
ALWAYS = False
