"""会话结束只认当前进行中的行动；旧结算不能再被读回来。"""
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
        asyncio.run(
            services.features.caiyao.enter(user_id, "end-guard-gather", "采药 结束")
        )
