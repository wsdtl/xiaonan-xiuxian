"""行路请求重试必须回放，不重新规划、不撞“已在此处”。"""
from __future__ import annotations

import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.features.xinglu import TravelRequest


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
