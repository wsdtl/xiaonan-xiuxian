"""判据 探险-104｜胜场结算

域：探险
规则来源：武器经验与新掉落实例原子结算，提前结束只领已解封场次，同请求不重复发奖
判什么：真实预演六场修士胜场，分别结算零场、一场和六场，成长和掉落共存且重试不重复。
不判什么：不判自然战斗强弱；只控制敌池和双方数值以稳定观测胜场。
覆盖：见 COVERS。
反例：成长和掉落各写一次 weapon/main 导致无法结算，或重试多发武器。
"""

import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import StateAddress
from game.core.exploration import ExplorationStartCommand, ExplorationStateError

COVERS = ("game/core/exploration/", "game/core/character/", "game/core/enemy/", "game/features/tanxian/", "game/cmd/行动/探险/", "data/玩法/行动/探险/展示/")
ALWAYS = False


@pytest.mark.parametrize("completed", (0, 1, 6))
def test_winning_rewards_and_replay(services, monkeypatch, completed):
    uid = f"winning-{completed}"
    asyncio.run(services.core.character.create(CharacterCreateCommand(
        uid, f"create-{uid}", f"胜场核对{completed}", "男", (15, 17), ""
    )))
    before = asyncio.run(services.core.character.profile(uid))
    generate = services.core.enemy.generate_groups
    execute = services.core.combat.execute
    calls = []

    def cultivators(**kwargs):
        return generate(**{**kwargs, "pool_names": ("登堂修士",),
                          "required_tier": "登堂", "unit_count_range": (1, 1)})

    async def win(request):
        calls.append(request)
        left = tuple(replace(s, attributes={
            **s.attributes, "力量": 1e9, "血气上限": 1e9,
            "神魂上限": 1e9, "速度": 100000,
        }, health=1e9, soul=1e9) for s in request.left_team)
        right = tuple(replace(s, health=1, soul=1, attributes={**s.attributes, "速度": 1})
                      for s in request.right_team)
        return await execute(replace(request, left_team=left, right_team=right))

    monkeypatch.setattr(services.core.enemy, "generate_groups", cultivators)
    monkeypatch.setattr(services.core.combat, "execute", win)
    command = ExplorationStartCommand(uid, f"start-{uid}", (uid,), seed=9)
    started = asyncio.run(services.core.exploration.start(command))
    assert len(calls) == 6
    assert asyncio.run(services.core.exploration.start(command)).replayed
    assert len(calls) == 6
    unclaimed = asyncio.run(services.core.character.profile(uid))
    assert len(unclaimed.weapons) == 1
    assert unclaimed.weapon.experience == before.weapon.experience
    now = started.started_at + timedelta(seconds=120 * completed)
    settled = asyncio.run(services.core.exploration.settle(uid, f"settle-{uid}", now=now))
    assert settled.battle_count == completed
    after = asyncio.run(services.core.character.profile(uid))
    assert after.level == before.level
    assert after.weapon.uid == before.weapon.uid
    assert len(after.weapons) == 1 + completed
    gained = settled.users[0].characters[0].weapon_experience if completed else 0
    expected = services.core.forging.advance_weapon(
        level=before.weapon.level, experience=before.weapon.experience, gained=gained
    )
    assert after.weapon.level == expected.level_after
    assert after.weapon.experience == expected.experience_after
    if completed:
        assert gained > 0
        rows = settled.users[0].weapons
        assert len(rows) == completed
        received = [w for w in after.weapons if w.uid != before.weapon.uid]
        assert sorted((w.content_id, w.stage, w.level) for w in received) == sorted(rows)
        assert all(w.level == 1 and w.experience == 0 and not w.equipped_laws for w in received)
    from game.cmd.行动.探险.reply import settlement_summary
    from message.renderers.plain_text import render_plain_text
    feature=services.features.tanxian
    shown=render_plain_text(settlement_summary(feature.copy(),feature,settled).document)
    assert ("所得武器" in shown) is bool(completed)
    if completed:
        from collections import Counter
        expected=Counter(f"{settled.users[0].character_name} · {services.core.data.entity('武器', number)['名称']} · {stage} · {level}级"
            for number,stage,level in settled.users[0].weapons)
        for label,count in expected.items():
            assert shown.count(label)==count
    address = StateAddress(uid, "weapon", "main")
    snapshot = asyncio.run(services.core.database.get(address))
    item_ids = {services.core.asset.SPIRIT_STONE_ID}
    item_ids.update(row[0] for user in settled.users for row in user.drops)
    def inventory_snapshot():
        return tuple((item_id, asyncio.run(services.core.asset.inventory_stacks(uid, item_id)))
                     for item_id in sorted(item_ids))
    inventory = inventory_snapshot()
    replay = asyncio.run(services.core.exploration.settle(uid, f"settle-{uid}", now=now))
    assert replay.replayed
    assert asyncio.run(services.core.database.get(address)) == snapshot
    assert inventory_snapshot() == inventory
    with pytest.raises(ExplorationStateError, match="已经结算"):
        asyncio.run(services.core.exploration.settle(uid, f"other-{uid}", now=now))
    assert asyncio.run(services.core.database.get(address)) == snapshot
    assert inventory_snapshot() == inventory
