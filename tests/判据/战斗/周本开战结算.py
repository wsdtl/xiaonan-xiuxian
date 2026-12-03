"""周本-001｜命令、满团战利品与限定件装配。"""
from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from launch.adapter.local import LocalEventHandler
from launch.message_events import _extract_native_command_links
from plugins.xiuxian.game import app, cmd  # noqa: F401 - 装载命令注册
from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand
from plugins.xiuxian.game.core.combat import CombatResult, CombatantResult
from plugins.xiuxian.game.core.companion.service import _instance_value
from plugins.xiuxian.game.core.data import materialize
from plugins.xiuxian.game.core.database import StateAddress, StateMutation, TransactionCommand
from plugins.xiuxian.game.features.zhouben import WeeklyError

COVERS = (
    "plugins/xiuxian/game/features/zhouben/",
    "plugins/xiuxian/game/cmd/活动/",
    "plugins/xiuxian/data/活动/周本/",
    "plugins/xiuxian/game/item_reference.py",
)
ALWAYS = False


async def _create(core, user, suffix):
    await core.character.create(CharacterCreateCommand(user, "create", "讨伐" + suffix, "男", (15, 17)))


def _activate(feature, monkeypatch, *, drop=None):
    event, = feature._events
    assert feature.current() is None
    now = datetime.now(timezone.utc)
    event = replace(event, opens=now - timedelta(hours=1), closes=now + timedelta(days=6))
    if drop is not None:
        event = replace(event, drops=tuple(row for row in event.drops if row[1] == drop))
    monkeypatch.setattr(feature, "_events", (event,))
    assert feature.current(event.opens) is event
    assert feature.current(event.closes) is None
    return event


def test_weekly_command_branch_and_actual_battle(services, monkeypatch):
    monkeypatch.setattr(app, "_services", services)
    core, feature = services.core, services.features.zhouben
    _activate(feature, monkeypatch)

    async def run():
        user = "weekly-solo"
        await _create(core, user, "独行")
        for command in ("周本", "周本 天灾", "周本 开启"):
            response = await LocalEventHandler.dispatch(game_user_id=user, raw_message=command)
            assert response.matched and len(response.replies) == 1
        _, links = _extract_native_command_links(response.replies[0].message.content, ())
        assert [(link.data, link.submit) for link in links] == [
            (f"周本 开启 {tier}", False) for tier in ("登堂", "入微", "圆融", "镇域", "天灾")
        ]
        response = await LocalEventHandler.dispatch(
            game_user_id=user, raw_message="周本 开启 登堂", event_id="weekly-solo-fight",
        )
        assert response.matched and len(response.replies) == 2
        committed = await core.database.committed_transaction(user, "weekly-solo-fight")
        assert committed is not None
        payload = materialize(committed.payload)
        assert payload["活动编号"] == "EV0001" and len(payload["参战者"]) == 1
        assert await services.features.zhanbao.view(payload["战报编号"]) is not None
        assert await feature.start(user, "weekly-solo-fight", "登堂") == payload
        with pytest.raises(WeeklyError):
            await feature.start(user, "weekly-solo-fight", "天灾")

    asyncio.run(run())


async def _companion(core, user):
    identifier = "500011"
    template = core.companion._new_instance(core.companion.definition(identifier), None)
    await core.database.commit(TransactionCommand(user, "join-companion", "判据", (
        StateMutation(user, "companion_instance", identifier, _instance_value(template, core.forging), 0),
        StateMutation(user, "companion_active", "main", {"道侣编号": identifier}, 0),
        StateMutation(user, "companion_relation", identifier, {
            "当前好感": 100, "首次圆满时间": None,
            "首次邀约时间": datetime.now(timezone.utc).isoformat(), "赠礼累计": {},
        }, 0),
    ), {}))


def _outcome(spec, alive):
    return CombatantResult(
        id=spec.id, name=spec.name, attributes=spec.attributes, level=spec.level,
        combatant_type=spec.combatant_type, health=spec.health if alive else 0,
        spirit=spec.spirit, soul=spec.soul, shield=0, statuses=(), cooldowns={},
        inventory={}, consumed_items={}, inventory_owner_id=spec.inventory_owner_id,
        skill_cursor=0, owner_id=spec.owner_id,
        initial_resources={"health": spec.health, "soul": spec.soul, "spirit": spec.spirit},
    )


@pytest.mark.parametrize("drop", ("SK0001", "IN0001", "WP0001"))
def test_weekly_reward_replay_and_equip(services, monkeypatch, drop):
    core, feature = services.core, services.features.zhouben
    event = _activate(feature, monkeypatch, drop=drop)
    count = 15 if drop == "WP0001" else 1
    users = tuple(f"weekly-{index:02}" for index in range(count))
    leader = users[0]

    async def win(request):
        assert len(request.left_team) == count * 2 and len(request.left_groups) == count
        boss, = request.right_team
        assert boss.level == 300 and boss.attributes["速度"] == pytest.approx(248) and len(boss.build) == 12
        left = tuple(_outcome(spec, count == 1 or spec.id != f"player:{users[-1]}")
                     for spec in request.left_team)
        right = _outcome(replace(boss, health=2532, soul=2193, spirit=2950), False)
        return CombatResult(left[0], right, 1, (), left_team=left, right_team=(right,), report={})

    monkeypatch.setattr(core.combat, "execute", win)

    async def run():
        for index, user in enumerate(users):
            await _create(core, user, chr(ord("甲") + index))
            await _companion(core, user)
        if count > 1:
            await core.sect.create(leader, "create-sect", "炎帝试战宗", (15,17))
            for user in users[1:]:
                await core.sect.invite(leader, user, "invite-" + user)
                await core.sect.accept(user, "join-sect")
            await core.sect.assemble(leader, "assemble")
            for user in users[1:]:
                await core.sect.join_follow(user, "follow")
            with pytest.raises(WeeklyError, match="请由当前行动组领队开启"):
                await feature.start(users[1], "not-leader", "天灾")
        first, repeat = await asyncio.gather(
            feature.start(leader, "reward", "天灾"),
            feature.start(leader, "reward", "天灾"),
        )
        assert first == repeat and first["结束"] == "胜利"
        assert len(first["掉落"]) == 1
        reports = await services.features.zhanbao.my_report_sections(leader)
        visible = (*reports.personal, *reports.team, *reports.sect)
        assert len(visible) == 1
        assert [row["武器经验"] for row in first["参战者"]] == (
            [900] * (count * 2 - 2) + [0, 900] if count > 1 else [900, 900]
        )
        monkeypatch.setattr(feature, "_events", (replace(event, opens=None, closes=None),))
        assert await feature.start(leader, "reward", "天灾") == first
        with pytest.raises(WeeklyError, match="没有开放"):
            await feature.start(leader, "closed", "天灾")
        prize = first["掉落"][0]
        assert (await services.features.chakan_wupin.inspect(prize["引用"])).detail.item_id == drop
        owner = next(row.game_user_id for row in await core.character.public_profiles(users)
                     if row.name == prize["得主"])
        if count > 1:
            assert owner != users[-1]
        if drop == "WP0001":
            matches = await core.character.find_weapon_instances(owner, drop)
            assert len(matches) == 1
            assert await core.character.find_weapon_instances(owner, prize["名称"]) == matches
            plan = await core.character.plan_weapon_equip(owner, weapon_uid=matches[0]["唯一编号"])
            await core.database.commit(TransactionCommand(owner, "equip", "判据", (plan,), {}))
            assert (await core.character.profile(owner)).weapon.content_id == drop
            assert (await core.character.combatant(owner)).momentum.source == drop
        else:
            category = "功法" if drop.startswith("SK") else "真意"
            await core.asset.cultivation_ownership(owner, category, drop, "05")
            plan = await core.character.plan_equip(owner, category=category, content_id=drop, grade_id="05", slot=1)
            operations = (plan.operation,)
            if plan.reserve_operation is not None:
                operations += (plan.reserve_operation,)
            await core.database.commit(TransactionCommand(owner, "equip", "判据", operations, {}))
            spec = await core.character.combatant(owner)
            snapshot = core.combat._runtime_snapshot(spec)
            assert any(card["编号"] == drop for card in snapshot.techniques)
        assert drop not in core.data.entities("武器" if drop == "WP0001" else category)

    asyncio.run(run())

