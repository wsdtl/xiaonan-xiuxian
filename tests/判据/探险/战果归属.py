"""判据 探险-105｜战果归属

域：探险
规则来源：按本场存活用户分战果，全灭按参与者保底，武器按种子逐把随机分配
判什么：灵石与普通物品整除余数丢弃；武器数量守恒、不可复制，且同种子不受集合顺序影响。
不判什么：不判有限样本下的均匀概率。
覆盖：见 COVERS。
反例：全部武器固定归编号最小者，已阵亡用户混入正常存活者分配，或全灭战果丢失。
"""

import asyncio
from dataclasses import replace

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.combat import CombatantSpec
from game.core.enemy import EnemyDrop, EnemyInstance, EnemyReward
from game.core.exploration import ExplorationStartCommand
from game.core.exploration.service import _allocate_rewards

COVERS = ("game/core/exploration/", "game/core/enemy/contracts.py")
ALWAYS = False


def test_loot_ownership_and_reproducibility():
    enemy = EnemyInstance("敌", CombatantSpec("loot-enemy", "敌", {}), EnemyReward(
        11, 100, (EnemyDrop("100001", "01", 5),),
        tuple(EnemyDrop("", "", 1, f"{710001 + index}", "灵器", 1) for index in range(12)),
    ))
    result = _allocate_rewards((enemy,), {"b", "a"}, ("a", "b", "dead"), seed=9)
    assert set(result) == {"a", "b"}
    assert all(row["灵石"] == 5 and row["掉落"][("100001", "01")] == 2 for row in result.values())
    assert sum(len(row["武器"]) for row in result.values()) == 12
    assert all(row["武器"] for row in result.values())
    assert result == _allocate_rewards((enemy,), {"a", "b"}, ("b", "a", "dead"), seed=9)
    assert result != _allocate_rewards((enemy,), {"a", "b"}, seed=10)
    fallback = _allocate_rewards((enemy,), set(), ("a", "b", "dead"), seed=9)
    assert set(fallback) == {"a", "b", "dead"}
    assert sum(row["灵石"] for row in fallback.values()) == 9
    assert sum(len(row["武器"]) for row in fallback.values()) == 12
    multiple = EnemyInstance("批量敌", enemy.combatant, EnemyReward(
        0, 0, (), (EnemyDrop("", "", 3, "710001", "凡器", 1),),
    ))
    assert len(_allocate_rewards((multiple,), {"a"})["a"]["武器"]) == 3
    assert _allocate_rewards((), set(), ("a", "b")) == {}


@pytest.mark.parametrize("wipe", (False, True))
def test_dead_users_in_real_exploration(services, monkeypatch, wipe):
    users = (f"fallen-{wipe}-a", f"fallen-{wipe}-b")
    for index, uid in enumerate(users):
        asyncio.run(services.core.character.create(CharacterCreateCommand(
            uid, f"create-{uid}", f"归属核对{wipe}{index}", "男", (15, 17), ""
        )))
    generate = services.core.enemy.generate_groups
    execute = services.core.combat.execute
    captured = []

    def cultivators(**kwargs):
        return generate(**{**kwargs, "pool_names": ("登堂修士",),
                          "required_tier": "登堂", "unit_count_range": (1, 1)})

    async def controlled_result(request):
        left = tuple(replace(s, attributes={
            **s.attributes, "力量": 1e9, "血气上限": 1e9,
            "神魂上限": 1e9, "速度": 100000,
        }, health=1e9, soul=1e9) for s in request.left_team)
        right = tuple(replace(s, health=1, soul=1, attributes={**s.attributes, "速度": 1})
                      for s in request.right_team)
        result = await execute(replace(request, left_team=left, right_team=right))
        # 控制战后死亡边界；后续分配、续战名单、预演持久化与结算都走真实链路。
        team = tuple(replace(s, health=0) if wipe or s.owner_id == users[0] else s
                     for s in result.left_results)
        captured.append(tuple(s.owner_id for s in team))
        return replace(result, left=team[0], left_team=team)

    monkeypatch.setattr(services.core.enemy, "generate_groups", cultivators)
    monkeypatch.setattr(services.core.combat, "execute", controlled_result)
    started = asyncio.run(services.core.exploration.start(
        ExplorationStartCommand(users[0], f"start-{wipe}", users, seed=9)
    ))
    settled = asyncio.run(services.core.exploration.settle(
        users[0], f"settle-{wipe}", now=started.ends_at
    ))
    by_user = {user.game_user_id: user for user in settled.users}
    if wipe:
        assert len(captured) == settled.battle_count == 1
        assert all(user.spirit_stones > 0 for user in by_user.values())
        assert sum(len(user.weapons) for user in by_user.values()) == 1
        assert all(user.characters[0].weapon_experience == 0 for user in by_user.values())
    else:
        assert len(captured) == settled.battle_count == 6
        assert all(team == (users[1],) for team in captured[1:])
        assert by_user[users[0]].spirit_stones == 0
        assert not by_user[users[0]].weapons
        assert by_user[users[0]].characters[0].weapon_experience == 0
        assert len(by_user[users[1]].weapons) == 6
        assert by_user[users[1]].characters[0].weapon_experience > 0
