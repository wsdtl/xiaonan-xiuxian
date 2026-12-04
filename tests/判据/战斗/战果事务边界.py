"""判据 战斗-194｜战果事务边界

域：战斗
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证战果交割整体回滚、开始准入来源、请求回放与探险伤势链接。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import uuid
from collections import Counter
from urllib.parse import quote


from dataclasses import replace


from datetime import timedelta


import pytest


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand
from plugins.xiuxian.game.core.battle_rewards import (
    LootRules, PlayerLoot, allocate_battle_loot, eligible_loot_players,
)
from plugins.xiuxian.game.core.combat import CombatantSpec
from plugins.xiuxian.game.core.combat.contracts import CombatantResult, CombatResult
from plugins.xiuxian.game.core.enemy import EnemyDrop, EnemyReward
from plugins.xiuxian.game.core.asset import CultivationAcquisition
from plugins.xiuxian.game import app
from plugins.xiuxian.game.cmd.access_guard import register_game_access_guard, unregister_game_access_guard
from launch.adapter import dispatch_local_message
from launch.adapter.qq_protocol.render import render_qq_message
from launch.message_events import snapshot_from_message
from message import render_local_message
from plugins.xiuxian.game.core.injury import PLAYER_KEY, STATE_TYPE


from plugins.xiuxian.game.core.database import StateAddress, StateConflictError, StateMutation, TransactionCommand


from plugins.xiuxian.game.core.exploration import ExplorationStartCommand, ExplorationConflictError


from plugins.xiuxian.game.core.medicine import PreparedBattleMedicine


import plugins.xiuxian.game.core.sect_war.service as war_module
import plugins.xiuxian.game.core.exploration.service as exploration_module


COVERS = ('plugins/xiuxian/game/core/exploration/', 'plugins/xiuxian/game/core/sect_war/', 'plugins/xiuxian/game/core/asset/', 'plugins/xiuxian/game/core/database/', 'plugins/xiuxian/game/core/duel/', 'plugins/xiuxian/game/core/action_group/',
    "plugins/xiuxian/game/cmd/行动/探险/__init__.py",
    "plugins/xiuxian/game/cmd/行动/探险/reply.py",
    "plugins/xiuxian/game/features/tanxian/",
    "plugins/xiuxian/game/cmd/查看与工具/角色/reply.py",
    "plugins/xiuxian/game/features/chakan_juese/contracts.py",
    "plugins/xiuxian/game/features/chakan_juese/service.py",
    "plugins/xiuxian/templates/探险-结束.md",
    "plugins/xiuxian/templates/探险-失败.md",
    "plugins/xiuxian/templates/人物.md",
    "plugins/xiuxian/game/core/battle_rewards.py",
    "plugins/xiuxian/game/core/enemy/",
    "plugins/xiuxian/data/战斗/规则/战利品分配.json",
    "plugins/xiuxian/data/玩法/行动/探险/规则/探险.json",
)


ALWAYS = False


async def _create(core, suffix, label):
    uid = "terminal-"+label+"-"+suffix
    display = "".join(chr(ord("甲")+int(c,16)) for c in suffix)
    await core.character.create(CharacterCreateCommand(uid, "create-"+uid, "结算"+label+display, "男", (15,17), ""))
    reserve = await core.asset.plan_formation_reserve_acquisition(uid, "530010", "01")
    await core.database.commit(TransactionCommand(uid, "reserve", "判据准备", (reserve.operation,), {}))
    await core.formation.arm(uid, "arm", reserve.stack.state_key)
    prepared = await core.character.plan_battle_medicine(uid, medicine=PreparedBattleMedicine("120023", "01"))
    await core.database.commit(TransactionCommand(uid, "pill", "判据准备", (prepared.operation,), {}))
    return uid


async def _snapshots(core, users):
    rows = []
    for uid in users:
        rows.append(await core.database.list_for_user(uid))
    return tuple(rows)


def _fail_final_write(core, monkeypatch, business, uid):
    commit = core.database.commit
    attempts = []
    async def commit_with_conflict(command):
        if command.business_type == business:
            attempts.append(command)
            if len(attempts) == 1:
                # 在真实SQLite事务末尾制造版本冲突，前面已执行的操作必须整体回滚。
                command = replace(command, operations=(*command.operations,
                    StateMutation(uid, "terminal_conflict", "main", {}, 999)))
        return await commit(command)
    monkeypatch.setattr(core.database, "commit", commit_with_conflict)
    return attempts


_LOOT_SAMPLE = (
    EnemyReward(301, 80, (EnemyDrop("100005", "01", 1),),
                (EnemyDrop("", "", 1, "710001", "凡器"),)),
    EnemyReward(456, 120, (EnemyDrop("100005", "01", 1), EnemyDrop("400302", "01", 1, category="功法"))),
)


def test_loot_eligibility_and_single_item_remainders():
    players = ("甲", "乙", "丙")
    living = {"乙"}
    assert eligible_loot_players(living, players, defeated=True, all_dead_fallback=True) == living
    assert eligible_loot_players(set(), players, defeated=True, all_dead_fallback=True) == set(players)
    assert not eligible_loot_players(set(), players, defeated=True, all_dead_fallback=False)
    assert not eligible_loot_players(set(), players, defeated=False, all_dead_fallback=True)
    rules = LootRules(("武器", "功法", "真意"), True)
    loot = allocate_battle_loot(
        (EnemyReward(2, 0, (EnemyDrop("210001", "01", 1), EnemyDrop("210001", "02", 1))),),
        set(players), rules, seed=4,
    )
    assert sorted(row.spirit_stones for row in loot.values()) == [0, 1, 1]
    assert sum((row.items for row in loot.values()), Counter()) == {("210001", "01"): 1, ("210001", "02"): 1}


@pytest.mark.parametrize(("count", "all_dead", "companion_only"), [
    (1, False, False), (3, False, False), (15, False, False), (3, True, False), (3, False, True),
])
def test_exploration_loot_is_conserved_and_weapon_experience_is_per_role(
    services, monkeypatch, count, all_dead, companion_only,
):
    from plugins.xiuxian.game.cmd.行动.探险.reply import settlement_values
    from plugins.xiuxian.game.core.companion.service import _instance_value
    from plugins.xiuxian.game.md_branch import render_branch

    core = services.core
    generate = core.enemy.generate_groups

    def two_enemies(**kwargs):
        (group,) = generate(**{**kwargs, "unit_count_range": (2, 2)})
        return (replace(group, combatants=tuple(
            replace(enemy, reward=reward) for enemy, reward in zip(group.combatants, _LOOT_SAMPLE, strict=True)
        )),)

    def result_for(spec, *, defeated):
        return CombatantResult(
            id=spec.id, name=spec.name, attributes=spec.attributes, level=spec.level,
            combatant_type=spec.combatant_type, health=0 if defeated else spec.health,
            spirit=spec.spirit, soul=spec.soul, shield=0, statuses=(), cooldowns={},
            inventory=spec.inventory, consumed_items={}, inventory_owner_id=spec.inventory_owner_id,
            skill_cursor=0, owner_id=spec.owner_id,
        )

    async def fixed_battle(request):
        leader = request.left_team[0].id
        left = tuple(result_for(spec, defeated=all_dead or (companion_only and spec.id == leader))
                     for spec in request.left_team)
        right = tuple(result_for(replace(spec, health=0, soul=1, spirit=1), defeated=True)
                      for spec in request.right_team)
        return CombatResult(left[0], right[0], actions=1, events=(), left_team=left, right_team=right)

    monkeypatch.setattr(core.enemy, "generate_groups", two_enemies)
    monkeypatch.setattr(core.combat, "execute", fixed_battle)

    async def run():
        suffix = uuid.uuid4().hex[:8]
        # 逐个建角色：并发写会争 SQLite 写锁，超时后报 readonly。
        # 真实流程里角色是一个一个建的，不需要并发。
        users = tuple([await _create(core, suffix, chr(ord("甲") + i)) for i in range(count)])
        owner = users[0]
        if companion_only:
            companion = core.companion._new_instance(core.companion.definition("500001"), None)
            await core.database.commit(TransactionCommand(owner, "companion", "判据准备", (
                StateMutation(owner, "companion_instance", "500001", _instance_value(companion, core.forging), 0),
                StateMutation(owner, "companion_active", "main", {"道侣编号": "500001"}, 0),
                StateMutation(owner, "companion_relation", "500001", {
                    "当前好感": 100, "首次邀约时间": "2026-11-18T00:00:00+00:00", "赠礼累计": {},
                }, 0),
            ), {}))
        if all_dead:
            for user in users:
                plan = await core.asset.plan_cultivation_acquisitions(
                    user, (CultivationAcquisition("功法", "400302", "01"),),
                )
                await core.database.commit(TransactionCommand(user, "existing-card", "判据准备", plan.operations, {}))
        settle_prefix = count == 3 and not all_dead and not companion_only
        if settle_prefix:
            monkeypatch.setattr(core.exploration, "_rules", {**core.exploration._rules, "最多场数": 2})
        started = await core.exploration.start(
            ExplorationStartCommand(owner, "shared-start", users, seed=27, single_battle=not settle_prefix)
        )
        settled = await core.exploration.settle(
            owner, "shared-settle", now=started.ends_at, battle_count=1 if settle_prefix else None,
        )
        assert settled.battle_count == 1 and settled.early == settle_prefix
        assert settled.defeated_enemies == 2
        assert settled.total_spirit_stones == 757
        assert sorted(row.spirit_stones for row in settled.users) == [
            *(757 // count for _ in range(count - 757 % count)),
            *(757 // count + 1 for _ in range(757 % count)),
        ]
        assert sum(quantity for row in settled.users for item, _, quantity in row.drops if item == "100005") == 2
        assert max(quantity for row in settled.users for item, _, quantity in row.drops if item == "100005") == (2 if count == 1 else 1)
        (weapon_user,) = [row for row in settled.users if row.weapons]
        assert weapon_user.weapons == (("710001", "凡器", 1),)
        (card_user,) = [row for row in settled.users if row.card_acquisitions]
        assert card_user.card_acquisitions == (("400302", "01", "复悟" if all_dead else "新得"),)
        assert count == 1 or weapon_user.game_user_id != card_user.game_user_id
        assert await core.asset.cultivation_ownership(card_user.game_user_id, "功法", "400302", "01")
        assert all(role.weapon_experience == (200 if role.alive else 0)
                   for row in settled.users for role in row.characters)
        if companion_only:
            leader_summary = settled.users[0]
            assert leader_summary.spirit_stones > 0
            assert {(role.companion, role.weapon_experience) for role in leader_summary.characters} == {
                (False, 0), (True, 200),
            }
        feature = services.features.tanxian
        rendered = render_branch("探险-结束", settlement_values(feature, settled, feature.resources()))
        assert rendered.count(f"武器经验 +{0 if all_dead else 200}") == count
        assert ("复悟" if all_dead else "新得") in rendered
        after = await _snapshots(core, users)
        replay = await core.exploration.settle(owner, "shared-settle", now=started.ends_at)
        assert replay.replayed and replay.users == settled.users
        assert await _snapshots(core, users) == after

    asyncio.run(run())


@pytest.mark.parametrize(
    ("injury_id", "treasure_id"), ((None, "540007"), ("620019", "540018"), (None, "540006")),
)
def test_active_exploration_executes_and_stores_one_battle(services, monkeypatch, injury_id, treasure_id):
    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    core = services.core
    execute = core.combat.execute
    calls = 0

    async def count_battle(*args, **kwargs):
        nonlocal calls
        calls += 1
        (request,) = args
        (player,) = request.left_team
        # 固定一个高血量木桩对手：玩家先手，木桩不会秒杀玩家，也不会被一击打死。
        # 这样自动用药必定发生，灵宝恢复增幅与战果事务不依赖随机敌人。
        target = CombatantSpec(
            id="fixed-battle-target",
            name="木桩",
            attributes={
                "力量": 10,
                "血气上限": 10_000_000,
                "神魂上限": 1,
                "精神上限": 1,
                "防御": 0,
                "速度": 0,
                "命中率": 100,
                "闪避率": 0,
                "暴击率": 0,
                "抗暴率": 0,
                "伤害加成": 0,
                "伤害减免": 0,
                "格挡率": 0,
                            },
            health=10_000_000,
        )
        player = replace(
            player,
            attributes={**player.attributes, "速度": 100000},
            health=50,
            medicine_threshold=0.9,
        )
        request = replace(
            request,
            left_team=(player,),
            right_team=(target,),
            left_groups=(),
            right_groups=(),
            field=None,
        )
        return await execute(request, **kwargs)

    monkeypatch.setattr(core.combat, "execute", count_battle)

    async def run():
        uid = await _create(core, uuid.uuid4().hex[:8], "甲")
        treasure = core.innate_treasure.resolve(treasure_id)
        for request_id, plan in (
            ("acquire-report-treasure", core.innate_treasure.plan_acquire),
            ("equip-report-treasure", core.innate_treasure.plan_equip),
        ):
            change = await plan(uid, treasure_id)
            await core.database.commit(TransactionCommand(uid, request_id, "判据准备", (change.operation,), {}))
        if treasure.effect.node == "恢复丹生效":
            healing_count = sum(
                stack.quantity for stack in await core.asset.inventory_stacks(uid, "100005")
            )
            assert healing_count > 0
            address = StateAddress(uid, "character", "main")
            character = await core.database.get(address)
            value = {
                **character.value,
                "自动用药": True,
                "资源": {**character.value["资源"], "血气": 1},
            }
            await core.database.commit(TransactionCommand(
                uid, "prepare-recovery-treasure", "判据准备",
                (StateMutation(uid, address.state_type, address.state_key, value, character.version),),
                {},
            ))
        item_id = "210001"
        item_name = core.data.entity("基础物品", item_id)["名称"]

        def fixed_loot(_rewards, _receivers, _rules, *, seed):
            return {uid: PlayerLoot(items=Counter({(item_id, "01"): 1}))}

        # 固定分配入口的掉落，以隔离战斗随机结果，实际开战与结算仍经正常服务。
        monkeypatch.setattr(exploration_module, "allocate_battle_loot", fixed_loot)
        if injury_id is not None:
            await core.database.commit(TransactionCommand(
                uid, "injury", "判据准备",
                (StateMutation(uid, STATE_TYPE, PLAYER_KEY, {
                    "主体": PLAYER_KEY,
                    "伤势": [{
                        "编号": injury_id, "层数": 1, "获得顺序": 1, "疗养进度": 0,
                        "来源": [{"战斗编号": "判据战斗", "类别": "外来伤势"}],
                    }],
                }, 0),),
                {},
            ))
        result = await dispatch_local_message(
            game_user_id=uid, raw_message="探险", event_id="single-exploration"
        )
        assert result.matched
        sticker, receipt = (reply.message for reply in result.replies)
        assert render_local_message(sticker).kind == "image"
        page = render_local_message(receipt)
        qq = render_qq_message(receipt)
        assert '{{' not in page.content
        assert calls == 1
        battles = await core.database.list_for_user(uid, state_type="exploration_battle")
        assert len(battles) == 1
        started = await core.exploration.committed_start(uid, "single-exploration")
        assert started is not None and started.battle_count == 1
        settled = await core.exploration.settle(
            uid, "single-exploration:立即", expected_session_id=started.session_id
        )
        assert settled.replayed and settled.battle_count == settled.total_battles == 1
        summary = settled.users[0]
        address = StateAddress(uid, exploration_module.SETTLEMENT_STATE, started.session_id)
        recorded = await core.database.get(address)
        (saved_user,) = recorded.value["用户结果"]
        saved_activation = saved_user["先天灵宝"]
        assert "结果" not in saved_activation
        original_grade = core.asset.grade("01").name
        if treasure_id == "540007":
            assert saved_activation["物品名称"] == item_name
            assert saved_activation["原品级"] == original_grade
            upgraded_grade = core.asset.grade("02").name
            assert saved_activation["升后品级"] == upgraded_grade
            assert summary.drops == ((item_id, "02", 1),)
            caption = f"{original_grade}{item_name} × 1升为{upgraded_grade}品"
        elif treasure_id == "540018":
            assert saved_activation["物品名称"] == item_name
            assert saved_activation["原品级"] == original_grade
            assert saved_activation["额外数量"] == 1
            assert summary.drops == ((item_id, "01", 2),)
            caption = f"额外获得{original_grade}{item_name} × 1"
        else:
            multiplier = treasure.effect.values["比例"]
            assert saved_activation["恢复增幅"] == multiplier
            consumed = sum(quantity for number, _, quantity in summary.consumed if number == "100005")
            assert consumed > 0
            remaining = sum(stack.quantity for stack in await core.asset.inventory_stacks(uid, "100005"))
            assert healing_count == consumed + remaining
            caption = f"自动恢复丹恢复量提高{multiplier:.0%}"
        for number, grade_id, _ in (*summary.drops, *summary.consumed):
            command = quote(f"查看 {grade_id}{number}", safe="")

        historical = {
            **recorded.value,
            "用户结果": [{
                **saved_user,
                "先天灵宝": {
                    "编号": treasure_id, "名称": treasure.name, "权柄": treasure.authority, "结果": caption,
                },
            }],
        }
        await core.database.commit(TransactionCommand(
            uid, "historical-exploration-treasure", "判据准备",
            (StateMutation(uid, address.state_type, address.state_key, historical, recorded.version),), {},
        ))
        before_replay = await core.database.list_for_user(uid)
        legacy = await core.exploration.settle(
            uid, "single-exploration:立即", expected_session_id=started.session_id,
        )
        assert legacy.replayed and legacy.users[0].drops == summary.drops
        assert await core.database.list_for_user(uid) == before_replay
        from plugins.xiuxian.game.cmd.行动.探险.reply import settlement_values
        from plugins.xiuxian.game.md_branch import render_branch

        feature = services.features.tanxian
        pass  # 文本不设断言
        if treasure_id == "540006":
            activation = summary.treasure_activation
            assert activation is not None
            for ratio in (0.004, None):
                variant = replace(summary, treasure_activation=replace(activation, recovery_ratio=ratio))
                values = settlement_values(feature, replace(settled, users=(variant,)), feature.resources())
                rendered = render_branch("探险-结束", values)
                if ratio is None:
                    pass  # 文本不设断言
                else:
                    pass  # 文本不设断言
        (character,) = summary.characters
        if injury_id is not None:
            injury = next(item for item in character.injuries if item.injury_id == injury_id)
            assert injury.name == core.data.entity("伤势", injury_id)["名称"]
            expected = f"查看 {injury_id}"
            (link,) = [
                item for item in snapshot_from_message(receipt).interactions
                if item.kind == "command_link" and item.label == f"{injury.name} × {injury.stacks}"
            ]
            assert link.data == expected
            overview = await dispatch_local_message(game_user_id=uid, raw_message="人物")
            assert overview.matched
            (overview_reply,) = overview.replies
            assert any(
                item.kind == "command_link" and item.data == expected
                for item in snapshot_from_message(overview_reply.message).interactions
            )
            detail = await dispatch_local_message(game_user_id=uid, raw_message=link.data)
            assert detail.matched
            (detail_reply,) = detail.replies
        elif not character.injuries:
            pass
        feature = services.features.tanxian
        assert feature.item_names("160003", "") == (core.data.entity("丹药", "160003")["名称"], "")
        assert feature.item_names("100001", "01") == (core.data.entity("丹药", "100001")["名称"], "黄品")

    register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        unregister_game_access_guard()


@pytest.mark.parametrize("phase", ("start", "settle"))
def test_exploration_transaction_rolls_back_and_retries_once(services, monkeypatch, phase):
    async def run():
        core = services.core
        uid = await _create(core, uuid.uuid4().hex[:8], "甲")
        command = ExplorationStartCommand(uid, "start", (uid,), seed=19)
        if phase == "settle":
            started = await core.exploration.start(command)
            assert await core.formation.prepared(uid) is None
            assert (await core.character.profile(uid)).prepared_battle_medicine is None
            battles = await core.database.list_for_user(uid, state_type="exploration_battle")
            assert battles and all(set(row.value) == {
                "探险编号", "场次", "战败敌人", "分配灵石", "分配物品", "用户明细"
            } for row in battles)
            core.exploration._battle_reports.cleanup(now_timestamp=1e12, max_rows=0)
        before = await _snapshots(core, (uid,))
        business = "普通探险开始" if phase == "start" else "普通探险结算"
        attempts = _fail_final_write(core, monkeypatch, business, uid)
        async def perform():
            if phase == "start":
                return await core.exploration.start(command)
            return await core.exploration.settle(uid, "settle", now=started.ends_at)
        with pytest.raises(ExplorationConflictError):
            await perform()
        assert await _snapshots(core, (uid,)) == before
        assert await core.database.committed_transaction(uid, "start" if phase == "start" else "settle") is None
        result = await perform()
        assert len(attempts) == 2
        after = await _snapshots(core, (uid,))
        replay = await perform()
        assert replay.replayed
        assert await _snapshots(core, (uid,)) == after
        assert len(attempts) == 2
        if phase == "start":
            assert await core.formation.prepared(uid) is None
            assert (await core.character.profile(uid)).prepared_battle_medicine is None
            moved = await _create(core, uuid.uuid4().hex[:8], "乙")
            saved_after_resource = None
            commit = core.database.commit
            async def drain_before_start(command):
                nonlocal saved_after_resource
                if command.business_type == "普通探险开始":
                    plan = await core.character.plan_battle_settlement(moved, health=0, spirit=0, soul=0)
                    await commit(TransactionCommand(moved, "resource", "判据准备", plan.operations, {}))
                    saved_after_resource = await _snapshots(core, (moved,))
                return await commit(command)
            monkeypatch.setattr(core.database, "commit", drain_before_start)
            with pytest.raises(ExplorationConflictError):
                await core.exploration.start(ExplorationStartCommand(
                    moved, "source-start", (moved,), seed=19))
            assert saved_after_resource is not None
            assert await _snapshots(core, (moved,)) == saved_after_resource
            assert await core.database.committed_transaction(moved, "source-start") is None
        else:
            recovered = await core.character.plan_battle_settlement(uid, health=1e6, soul=1e6, spirit=1e6)
            await core.database.commit(TransactionCommand(uid, "recover", "判据准备", recovered.operations, {}))
            await core.exploration.start(replace(command, request_id="next-start", seed=20))
            current = await _snapshots(core, (uid,))
            original = await perform()
            assert original.replayed and original.session_id == result.session_id
            assert await _snapshots(core, (uid,)) == current
    asyncio.run(run())


@pytest.mark.parametrize("phase", ("start", "settle"))
def test_sect_war_transaction_rolls_back_and_retries_once(services, monkeypatch, phase):
    async def run():
        core = services.core
        suffix = uuid.uuid4().hex[:8]
        users = tuple([await _create(core, suffix, label) for label in ("甲", "乙")])
        names = []
        for uid in users:
            name = (await core.character.profile(uid)).name+"宗"
            names.append(name)
            await core.sect.create(uid, "sect", name, (0,0))
            await core.sect.assemble(uid, "follow")
        war = core.sect_war
        challenge = await war.challenge(users[0], names[1], "challenge")
        if phase == "settle":
            started = await war.accept_and_start(users[1], "accept")
            monkeypatch.setattr(war_module, "_now", lambda: started.ends_at+timedelta(seconds=1))
        before = await _snapshots(core, users)
        shared_before = await core.database.get_shared_entity("宗门战", challenge.war_id)
        business = "接受并开始宗门战" if phase == "start" else "结算宗门战"
        attempts = _fail_final_write(core, monkeypatch, business, users[0])
        async def perform():
            if phase == "start":
                return await war.accept_and_start(users[1], "accept")
            return await war.current(users[0], "settle")
        with pytest.raises(StateConflictError):
            await perform()
        assert await _snapshots(core, users) == before
        assert await core.database.get_shared_entity("宗门战", challenge.war_id) == shared_before
        await perform()
        assert len(attempts) == 2
        after = await _snapshots(core, users)
        shared_after = await core.database.get_shared_entity("宗门战", challenge.war_id)
        if phase == "settle":
            await war.view(users[0], challenge.war_id)
            assert len(attempts) == 2
            assert await _snapshots(core, users) == after
            assert await core.database.get_shared_entity("宗门战", challenge.war_id) == shared_after
        else:
            for uid in users:
                assert await core.formation.prepared(uid) is None
                assert (await core.character.profile(uid)).prepared_battle_medicine is None
    asyncio.run(run())


def test_duel_invites_are_exclusive_and_accept_checks_live_admission(services, monkeypatch):
    from plugins.xiuxian.game.core.duel import DuelStartCommand, DuelError
    from plugins.xiuxian.game.core.player_state import StateTransitionCommand
    async def run():
        core = services.core
        suffix = uuid.uuid4().hex[:8]
        a, b = tuple([await _create(core, suffix, label) for label in ("丙", "丁")])
        commit = core.database.commit
        gate = asyncio.Event()
        count = 0
        async def overlap(command):
            nonlocal count
            if command.business_type == "发起切磋":
                count += 1
                if count == 2: gate.set()
                await gate.wait()
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", overlap)
        results = await asyncio.wait_for(asyncio.gather(
            core.duel.start(DuelStartCommand(a, b, "a-b")),
            core.duel.start(DuelStartCommand(b, a, "b-a")), return_exceptions=True), 15)
        assert sum(isinstance(r, DuelError) for r in results) == 1
        challenge = next(r for r in results if not isinstance(r, Exception))
        monkeypatch.setattr(core.database, "commit", commit)
        execute = core.combat.execute
        async def start_activity(request):
            result = await execute(request)
            plan = await core.player_state.plan_transition(StateTransitionCommand(
                a, "busy", "行为", "520003", {"闭关编号": "audit"}))
            await commit(TransactionCommand(a, "busy", "判据准备", (plan.mutation,), {}))
            return result
        monkeypatch.setattr(core.combat, "execute", start_activity)
        with pytest.raises(DuelError):
            await core.duel.accept(challenge.target_leader_user_id, "accept")
        assert await core.database.committed_transaction(challenge.target_leader_user_id, "accept") is None
        assert await core.database.get(StateAddress(challenge.target_leader_user_id, "duel_challenge", "main")) is not None
    asyncio.run(run())


def test_exploration_commands_stop_on_missing_active_session_index(services, monkeypatch):
    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    core = services.core

    async def run():
        uid = await _create(core, uuid.uuid4().hex[:8], "甲")

        async def dispatch(command, event):
            result = await dispatch_local_message(game_user_id=uid, raw_message=command, event_id=event)
            assert result.matched
            reply, = result.replies
            local = render_local_message(reply.message)
            qq = render_qq_message(reply.message)
            if local.kind == "text":
                assert local.content == qq["content"]
            else:
                if local.kind == "text":
                    assert local.content == qq["content"]
                else:
                    assert local.content == qq["markdown"]["content"]
            return local.content

        await dispatch("结束探险", "inactive-exploration")
        await services.features.tanxian.start(uid, "start-valid-exploration")
        index = await core.database.get(StateAddress(uid, "exploration_latest", "main"))
        await core.database.commit(TransactionCommand(
            uid, "remove-exploration-index", "判据准备",
            (StateMutation(uid, "exploration_latest", "main", None, index.version),), {},
        ))
        before = await core.database.list_for_user(uid)

        async def unexpected_start(*args, **kwargs):
            pytest.fail("缺少探险索引时不能进入开局流程")

        monkeypatch.setattr(services.features.tanxian, "start", unexpected_start)
        for command, event in (("探险", "broken-progress"), ("结束探险", "broken-settlement")):
            content = await dispatch(command, event)
            pass  # 文本不设断言
            assert await core.database.committed_transaction(uid, event) is None
        assert await core.database.list_for_user(uid) == before

    register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        unregister_game_access_guard()


def test_duel_accept_cannot_erase_replacement_invite(services, monkeypatch):
    from plugins.xiuxian.game.core.duel import DuelError, DuelStartCommand
    from plugins.xiuxian.game.core.duel import service

    async def run():
        core = services.core
        suffix = uuid.uuid4().hex[:8]
        owner, target, replacement_target = [
            await _create(core, suffix, label) for label in ("甲", "乙", "丙")
        ]
        original = await core.duel.start(DuelStartCommand(owner, target, "original"))
        execute = core.combat.execute
        expired = service._expired

        async def replace_invite(request):
            monkeypatch.setattr(
                service, "_expired",
                lambda value: value["切磋编号"] == original.challenge_id or expired(value),
            )
            await core.duel.start(DuelStartCommand(owner, replacement_target, "replacement"))
            return await execute(request)

        monkeypatch.setattr(core.combat, "execute", replace_invite)
        with pytest.raises(DuelError) as failed:
            await core.duel.accept(target, "accept-original")
        assert failed.value.reason == "状态变化"
        assert await core.database.committed_transaction(target, "accept-original") is None
        outgoing = await core.database.get(StateAddress(owner, "duel_outgoing", "main"))
        replacement = await core.database.get(
            StateAddress(replacement_target, "duel_challenge", "main")
        )
        assert outgoing.value == replacement.value
        assert outgoing.value["切磋编号"] != original.challenge_id

    asyncio.run(run())
