"""判据 角色-111｜兵势快照

域：角色
规则来源：当前装备武器的兵势进入战斗准备状态
判什么：人物不需要额外状态，武器自带兵势就能进入 combatant 与真实战斗。
不判什么：不判具体阶数增长。
覆盖：见 COVERS。
反例：兵势只写在武器定义，战斗快照读不到。
"""

import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.core.combat import CombatantSpec, CombatRequest
from game.core.combat.models import RuntimeCombatantSnapshot
from game.core.database import TransactionCommand

COVERS = ("game/core/character/", "data/物品/内容/武器/")
ALWAYS = False


def test_bingshi_enters_snapshot(services) -> None:
    game_user_id = "bingshi-snapshot"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-bingshi", "兵势甲", "男", (15, 17), ""
            )
        )
    )
    profile = asyncio.run(services.core.character.profile(game_user_id))
    assert profile.weapon.bingshi
    spec = asyncio.run(services.core.character.combatant(game_user_id))
    assert any(status.name.startswith("兵势") for status in spec.prepared_statuses)
    assert "兵势档·赤手空拳" in repr(spec.prepared_statuses)
    target = CombatantSpec(
        id="bingshi-snapshot-target",
        name="兵势快照靶",
        attributes={
            "力量": 0,
            "气血上限": 10000,
            "神魂上限": 10000,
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
        },
        health=10000,
        soul=10000,
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((spec,), (target,), seed=5, action_limit=20)
        )
    )
    assert any(
        status.name.startswith("兵势") for status in result.left_results[0].statuses
    )
    before = profile.weapon.bingshi
    uids, mutation, _ = asyncio.run(
        services.core.character.plan_weapon_batch(
            game_user_id, (("710007", "凡器", 1),)
        )
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                game_user_id, "swap-weapon", "测试换武器", (mutation,), {}
            )
        )
    )
    equip = asyncio.run(
        services.core.character.plan_weapon_equip(game_user_id, weapon_uid=uids[0])
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(game_user_id, "swap-equip", "测试换武器", (equip,), {})
        )
    )
    swapped = asyncio.run(services.core.character.profile(game_user_id))
    assert swapped.weapon.name == "落霞弓"
    assert swapped.weapon.bingshi != before
    swapped_spec = asyncio.run(services.core.character.combatant(game_user_id))
    assert any("落霞弓" in status.name for status in swapped_spec.prepared_statuses)
    assert "兵势档·落霞弓" in repr(swapped_spec.prepared_statuses)


def test_bingshi_tier_changes_derived_value(services) -> None:
    snapshot = RuntimeCombatantSnapshot(
        id="bingshi-tier",
        name="兵势阶测试",
        attributes={
            "气血上限": 1000,
            "神魂上限": 1000,
            "精神上限": 1000,
            "攻击": 100,
            "防御": 100,
            "暴击率": 0,
        },
        health=1000,
        spirit=1000,
        soul=1000,
        bingshi={
            "计量": "兵势档·测试",
            "阶": 0,
            "上限": 9,
            "基准": {},
            "每阶": [
                ["攻击", 4, "参战者属性"],
                ["暴击率", 2, "状态修正"],
            ],
        },
    )
    engine = services.core.combat._require_engine()
    fighter = engine._build_fighter(snapshot)
    assert fighter.bingshi is not None
    before = fighter.value("攻击")
    fighter.bingshi.tier = 5
    assert fighter.value("攻击") == before * 1.2
    assert fighter.value("暴击率") == 10
