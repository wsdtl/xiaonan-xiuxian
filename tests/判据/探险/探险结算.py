"""判据 探险-102｜完整结算

域：探险
规则来源：探险从开始到结算必须能跑通正式场次与用户结果
判什么：真实开始、按结束时间结算，不只在分配函数层面通过。
不判什么：不判强弱、是否战胜、是否掉武器。
覆盖：见 COVERS。
反例：开始能过、结算报错，或用户结果丢失。
"""

import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.core.exploration.contracts import ExplorationStartCommand

COVERS = ("game/core/exploration/", "game/core/character/")
ALWAYS = False


def test_exploration_start_and_settle(services) -> None:
    game_user_id = "explore-full"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-explore", "探险甲", "男", (15, 17), ""
            )
        )
    )
    started = asyncio.run(
        services.core.exploration.start(
            ExplorationStartCommand(game_user_id, "start-explore", (game_user_id,))
        )
    )
    settled = asyncio.run(
        services.core.exploration.settle(
            game_user_id, "settle-explore", now=started.ends_at
        )
    )
    assert settled.battle_count == started.battle_count
    assert settled.participant_count == 1
    assert len(settled.users) == 1
