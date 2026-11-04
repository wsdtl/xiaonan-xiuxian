"""判据 迁移-016｜行动会话守卫

域：行动
规则来源：当前代码行为与该领域测试
判什么：会话结束只认当前进行中的行动，旧结算不能再被读回来。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：行动会话守卫规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.features.biguan import RetreatFeatureError
from game.features.caiyao import HerbGatheringFeatureError
from game.features.tanxian import ExplorationFeatureError


def _create(services, user_id: str, xy: tuple[int, int] = (0, 0)) -> None:
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                user_id, f"create-{user_id}", "会话守卫", "男", xy, ""
            )
        )
    )


def test_retreat_cannot_replay_old_settlement(services) -> None:
    user_id = "guard-retreat"
    _create(services, user_id, (15, 16))
    started = asyncio.run(services.features.biguan.start(user_id, "start-guard-retreat"))
    settled = started.started_at + timedelta(seconds=1800)
    asyncio.run(
        services.features.biguan.settle(user_id, "settle-guard-retreat", now=settled)
    )

    # 同一请求重试仍可回放；新请求不能再读旧总结。
    asyncio.run(
        services.features.biguan.settle(user_id, "settle-guard-retreat", now=settled)
    )
    with pytest.raises(RetreatFeatureError):
        asyncio.run(services.features.biguan.exit(user_id, "exit-guard-retreat"))


def test_exploration_cannot_replay_old_settlement(services) -> None:
    user_id = "guard-exploration"
    _create(services, user_id)
    started = asyncio.run(services.features.tanxian.start(user_id, "start-guard-explore"))
    asyncio.run(
        services.features.tanxian.settle(
            user_id, "settle-guard-explore", now=started.ends_at
        )
    )
    with pytest.raises(ExplorationFeatureError):
        asyncio.run(services.features.tanxian.exit(user_id, "exit-guard-explore"))


def test_gathering_cannot_replay_old_settlement(services) -> None:
    user_id = "guard-gathering"
    _create(services, user_id)
    started = asyncio.run(services.features.caiyao.start(user_id, "start-guard-gather"))
    asyncio.run(
        services.features.caiyao.settle(
            user_id, "settle-guard-gather", now=started.maximum_ends_at
        )
    )

    # 同一请求重试仍可回放；新请求不能再读旧总结。
    asyncio.run(
        services.features.caiyao.settle(
            user_id, "settle-guard-gather", now=started.maximum_ends_at
        )
    )
    with pytest.raises(HerbGatheringFeatureError):
        asyncio.run(services.features.caiyao.exit(user_id, "end-guard-gather"))

COVERS = (
    "game/core/character/",
    "game/features/biguan/",
    "game/features/caiyao/",
    "game/features/tanxian/",
)
ALWAYS = False
