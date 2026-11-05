"""判据 闭关-102｜完整结算

域：闭关
规则来源：闭关从开始到结算必须能落地功法/真意两类感悟
判什么：真实开始、满轮结算，不只在预计算函数层面通过。
不判什么：不判本次随机是否一定出两张卡。
覆盖：见 COVERS。
反例：开始能过、结算报错，或结算结果类别混入旧类别。
"""

import asyncio
from datetime import timedelta

from game.core.character.contracts import CharacterCreateCommand
from game.core.retreat.contracts import RetreatStartCommand

COVERS = ("game/core/retreat/", "data/玩法/行动/闭关/")
ALWAYS = False


def test_retreat_start_and_settle(services) -> None:
    game_user_id = "retreat-full"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-retreat", "闭关甲", "男", (15, 17), ""
            )
        )
    )
    started = asyncio.run(
        services.core.retreat.start(
            RetreatStartCommand(game_user_id, "start-retreat", (game_user_id,), seed=7)
        )
    )
    settled = asyncio.run(
        services.core.retreat.settle(
            game_user_id,
            "settle-retreat",
            now=started.started_at + timedelta(hours=1),
        )
    )
    assert settled.completed_rounds == 6
    assert len(settled.users) == 1
    assert all(
        insight.category in {"功法", "真意"} for insight in settled.users[0].insights
    )
