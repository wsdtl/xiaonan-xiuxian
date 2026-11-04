"""判据 迁移-019｜自动寻路

域：行动
规则来源：当前代码行为与该领域测试
判什么：无功能地点发探险/闭关时自动寻路到最近可用地点；行路重试回放同一目的地；活动中行路被拒绝。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：自动寻路规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.database.contracts import TransactionCommand
from game.core.player_state.contracts import StateTransitionCommand
from game.core.world import LocationQuery
from game.features.xinglu import TravelQueryError, TravelRequest


def test_wild_exploration_moves_to_function_and_starts(services) -> None:
    user_id = "auto-travel-explore"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                user_id, "create-auto-explore", "自动寻路探险", "男", (0, 0), ""
            )
        )
    )
    result = asyncio.run(services.features.tanxian.start(user_id, "start-auto-explore"))
    current = asyncio.run(services.core.location.current(user_id))
    location = services.core.world.locate(LocationQuery(xy=current.xy))
    assert "探险" in location.available_functions
    assert result is not None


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


def test_park_retreat_moves_to_function_and_starts(services) -> None:
    user_id = "auto-travel-retreat"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                user_id, "create-auto-retreat", "自动寻路闭关", "女", (15, 16), ""
            )
        )
    )
    result = asyncio.run(services.features.biguan.start(user_id, "start-auto-retreat"))
    current = asyncio.run(services.core.location.current(user_id))
    location = services.core.world.locate(LocationQuery(xy=current.xy))
    assert "闭关" in location.available_functions
    assert result is not None

COVERS = (
    "game/core/character/",
    "game/core/database/",
    "game/core/player_state/",
    "game/core/world/",
    "game/features/xinglu/",
)
ALWAYS = False
