"""判据 角色-112｜意境九阶触发

域：角色
规则来源：九阶意境在战斗中从 0 涨到 9，并在高档触发质变
判什么：同一人物开九阶意境后，同一场战斗对靶伤害高于未开意境。
不判什么：不判具体触发轮次与伤害数值。
覆盖：见 COVERS。
反例：意境只改面板，不参与战斗行动。
"""
import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.core.combat import CombatantSpec, CombatRequest
from game.core.database import StateAddress, StateMutation, TransactionCommand

COVERS = ("game/core/character/", "data/战斗/内容/意境/")
ALWAYS = False

TARGET = {
    "力量": 0,
    "气血上限": 1000000,
    "神魂上限": 1000000,
    "精神上限": 1000,
    "防御": 0,
    "速度": 1,
    "命中率": 0,
    "闪避率": 0,
    "暴击率": 0,
    "抗暴率": 0,
    "伤害加成": 100,
    "伤害减免": 0,
    "格挡率": 0,
    "格挡减伤": 0,
}


def _target() -> CombatantSpec:
    return CombatantSpec(
        id="target", name="靶", attributes=TARGET, health=1000000, soul=1000000
    )


def _run(services, user_id: str) -> float:
    spec = asyncio.run(services.core.character.combatant(user_id))
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((spec,), (_target(),), seed=9, action_limit=10)
        )
    )
    return result.right_results[0].health


def test_nine_tier_yijing_triggers(services) -> None:
    user_id = "yijing-trigger"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user_id, "create-trigger", "意境触发", "男", (15, 17), "")
        )
    )
    plain = _run(services, user_id)
    snapshot = asyncio.run(
        services.core.database.get(StateAddress(user_id, "character", "main"))
    )
    character = dict(snapshot.value)
    character["意境"] = {"路": {"630001": 9}, "道行": 0}
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                user_id,
                "yijing-trigger-state",
                "测试九阶",
                (StateMutation(user_id, "character", "main", character, snapshot.version),),
                {},
            )
        )
    )
    triggered = _run(services, user_id)
    assert triggered < plain
