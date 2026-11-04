"""判据 迁移-031｜道侣使用

域：物品
规则来源：当前代码行为与该领域测试
判什么：道侣使用与道侣列表的入口边界。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：道侣使用规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.database.contracts import StateMutation, TransactionCommand
from game.cmd.关系.道侣结交 import reply as companion_reply
from game.features.daolv_shiyong import DaolvShiyongError
from message.renderers.plain_text import render_plain_text


def _create(services, user_id: str) -> None:
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                user_id, "create-daolv-use", "道侣使用测试", "男", (15, 17), ""
            )
        )
    )


def test_companion_use_has_its_own_rule_surface(services) -> None:
    user_id = "daolv-use-e2e"
    _create(services, user_id)
    feature = services.features.daolv_shiyong
    assert feature.status() is True

    redirect = asyncio.run(feature.use(user_id, "use-breakthrough", "140001"))
    assert redirect.kind == "redirect"
    assert redirect.actions[0].command == "帮助 道侣突破"

    with pytest.raises(DaolvShiyongError, match="不能给道侣使用"):
        asyncio.run(feature.use(user_id, "use-technique", "400001"))

    with pytest.raises(DaolvShiyongError):
        asyncio.run(feature.use(user_id, "use-medicine", "100001"))

    # 名称也要先解析到编号，再按编号前缀查道侣档案。
    with pytest.raises(DaolvShiyongError):
        asyncio.run(feature.use(user_id, "use-medicine-name", "小还丹"))

    with pytest.raises(DaolvShiyongError):
        asyncio.run(feature.use(user_id, "use-law", "700001 1"))


def test_companion_roster_only_lists_invited(services) -> None:
    user_id = "daolv-roster-e2e"
    _create(services, user_id)

    async def seed() -> None:
        await services.core.database.commit(
            TransactionCommand(
                user_id,
                "seed-daolv-roster",
                "测试置备",
                (
                    StateMutation(
                        user_id,
                        "companion_relation",
                        "500001",
                        {
                            "当前好感": "100",
                            "赠礼累计": {},
                            "首次圆满时间": "",
                            "首次邀约时间": "2026-10-29T00:00:00+00:00",
                        },
                        0,
                    ),
                    StateMutation(
                        user_id,
                        "companion_active",
                        "main",
                        {"道侣编号": "500001"},
                        0,
                    ),
                ),
                {},
            )
        )

    asyncio.run(seed())
    views = asyncio.run(services.features.daolv_jiejiao.roster(user_id))
    assert len(views) == 1
    assert views[0].is_active is True
    assert views[0].definition.companion_id == "500001"
    assert views[0].relation.current_affection == Decimal("100")
    message = companion_reply.roster(
        services.features.daolv_jiejiao.copy(), views
    )
    text = render_plain_text(message.document)
    assert "占位道侣001" in text
    assert "同行" in text

COVERS = (
    "game/cmd/",
    "game/core/character/",
    "game/core/database/",
    "game/features/daolv_shiyong/",
    "message/",
    "data/世界/内容/人物/",
)
ALWAYS = False
