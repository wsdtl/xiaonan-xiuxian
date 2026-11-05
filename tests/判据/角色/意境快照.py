"""判据 角色-111｜意境快照

域：角色
规则来源：武器九阶意境要进入人物战斗准备状态
判什么：人物状态里有一条已激活意境时，profile 与 combatant 都能读到。
不判什么：不判意境具体数值与战斗胜负。
覆盖：见 COVERS。
反例：意境只存在数据表，人物与战斗快照完全读不到。
"""
import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import StateAddress, StateMutation, TransactionCommand

COVERS = ("game/core/character/", "data/战斗/内容/意境/")
ALWAYS = False


def test_yijing_enters_snapshot(services) -> None:
    user_id = "yijing-snapshot"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user_id, "create-yijing", "意境甲", "男", (15, 17), "")
        )
    )
    snapshot = asyncio.run(
        services.core.database.get(StateAddress(user_id, "character", "main"))
    )
    character = dict(snapshot.value)
    character["意境"] = {"路": {"630001": 1}, "道行": 0}
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                user_id,
                "yijing-state",
                "测试意境",
                (StateMutation(user_id, "character", "main", character, snapshot.version),),
                {},
            )
        )
    )
    profile = asyncio.run(services.core.character.profile(user_id))
    assert profile.yijing
    spec = asyncio.run(services.core.character.combatant(user_id))
    assert spec.prepared_statuses
