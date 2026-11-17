"""判据 角色-154｜常驻属性装配

域：角色 / 道侣 / 战斗
规则来源：成长值包含升级、突破、血脉固定、功法固定；创建值不吃百分比。
判什么：55 名道侣的完整装配、突破增量进入百分比基数与实战派生、寿尽后三资源及器阶快照。
不判什么：不判具体构筑强弱。
覆盖：见 COVERS。
反例：突破已增加面板，但百分比漏乘；寿尽神魂仍取截断前的值。
"""
import asyncio
import random
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from game.core.companion.service import _instance_value
from game.core.database import StateMutation, TransactionCommand
from game.core.character.contracts import CharacterCreateCommand

COVERS = ("game/core/character/", "game/core/companion/", "game/core/enemy/", "game/core/combat/standing_base.py", "game/core/growth/", "data/角色/规则/成长/修士修炼.json")
ALWAYS = False


def _seed(core, uid, cid, *, permanent=0, expired=False):
    definition = core.companion.definition(cid)
    value = _instance_value(core.companion._new_instance(definition, None), core.forging)
    value["属性"]["力量"] += permanent
    if expired:
        value["等级"] += 4
        for name, amount in core.growth.cultivator_attribute_growth(4).items():
            value["属性"][name] += amount
        for name in ("血气", "神魂", "精神"):
            value["资源"][name] = value["属性"][name + "上限"]
    invited = "1000-01-01T00:00:00+00:00" if expired else datetime.now(timezone.utc).isoformat()
    asyncio.run(core.database.commit(TransactionCommand(uid, "seed-" + uid, "测试", (
        StateMutation(uid, "companion_instance", cid, value, 0),
        StateMutation(uid, "companion_active", "main", {"道侣编号": cid}, 0),
        StateMutation(uid, "companion_relation", cid, {"当前好感": 100, "首次圆满时间": None,
                      "首次邀约时间": invited, "赠礼累计": {}}, 0),
    ), {})))
    return definition, value


def test_all_companion_sources_and_breakthrough_percentage(services, data_service):
    core = services.core
    for cid in data_service.entities("道侣"):
        uid = "sources-" + cid
        definition, raw = _seed(core, uid, cid, permanent=7)
        spec = asyncio.run(core.companion.combatant(uid))
        creation = core.companion._initial_attributes(definition)
        for name in ("力量", "血气上限", "神魂上限", "精神上限", "防御"):
            assert spec.attributes[name] - spec.growth_base.get(name, 0) == pytest.approx(creation[name]), cid
        assert spec.loadout.weapon.grade == raw["武器"]["器阶"]
        assert spec.momentum.source == definition.weapon_id
        snapshot = core.combat._runtime_snapshot(spec)
        # 用同一真实装配快照通过战斗引擎观察 100% 基础加成，排除卡牌技能干扰。
        fighter = core.combat._require_engine()._build_fighter(replace(snapshot,
            attributes={**snapshot.attributes, "力量": snapshot.attributes["力量"] + 1000},
            techniques=({"能力": [{"能力": "百分比加成", "属性": "力量", "百分比": 100}]},),
            growth_percentages={}, dna=""))
        assert fighter.attributes["力量"] == pytest.approx(spec.attributes["力量"] + 1000 + spec.growth_base["力量"]), cid
        assert fighter.attributes["攻击"] == pytest.approx(fighter.attributes["力量"] * spec.attack_ratio)


def test_expired_companion_keeps_breakthrough_and_clamps_soul(services):
    core = services.core
    definition, raw = _seed(core, "expired-source", "500011", permanent=7, expired=True)
    spec = asyncio.run(core.companion.combatant("expired-source"))
    assert spec.bloodline_disabled
    fixed = core.companion._equipped_technique_fixed(spec.loadout)
    assert spec.growth_base.get("力量", 0) == pytest.approx(7 + fixed.get("力量", 0))
    for resource, value in (("血气", spec.health), ("神魂", spec.soul), ("精神", spec.spirit)):
        assert value <= spec.attributes[resource + "上限"]


def test_player_growth_breakthrough_and_expiry_health_alias(services):
    core = services.core
    uid = "player-sources"
    asyncio.run(core.character.create(CharacterCreateCommand(uid, "source-create", "人物来源核对", "男", (15, 17), "")))
    initial_spec = asyncio.run(core.character.combatant(uid))
    from game.core.database import StateAddress
    snapshot = asyncio.run(core.database.get(StateAddress(uid, "character", "main")))
    value = dict(snapshot.value)
    value["等级"] = 5
    attrs = dict(value["属性"])
    for name, amount in core.growth.cultivator_attribute_growth(4).items():
        attrs[name] += amount
    attrs["气血上限"] += 7
    value["属性"] = attrs
    asyncio.run(core.database.commit(TransactionCommand(uid, "source-level", "测试", (
        StateMutation(uid, "character", "main", value, snapshot.version),), {})))
    profile = asyncio.run(core.character.profile(uid))
    spec = asyncio.run(core.character.combatant(uid))
    assert spec.attributes["血气上限"] == spec.attributes["气血上限"]
    assert spec.attributes["血气上限"] == dict(profile.standing_attributes)["血气上限"]
    assert spec.growth_base["血气上限"] == spec.growth_base["气血上限"]
    growth = core.growth.cultivator_attribute_growth(4)
    expected_growth = initial_spec.growth_base.get("血气上限", 0) + growth.get("气血上限", growth.get("血气上限", 0)) + 7
    assert spec.growth_base["血气上限"] == pytest.approx(expected_growth)
    value["修行日数"] = 100000
    snapshot = asyncio.run(core.database.get(StateAddress(uid, "character", "main")))
    asyncio.run(core.database.commit(TransactionCommand(uid, "source-age", "测试", (
        StateMutation(uid, "character", "main", value, snapshot.version),), {})))
    profile = asyncio.run(core.character.profile(uid))
    spec = asyncio.run(core.character.combatant(uid))
    assert profile.lifespan_full and spec.bloodline_disabled
    fixed = core.character._equipped_technique_fixed(spec.loadout)
    assert spec.growth_base["血气上限"] == pytest.approx(7 + fixed.get("气血上限", fixed.get("血气上限", 0)))
    assert dict(profile.standing_attributes)["血气上限"] == spec.attributes["血气上限"]


def test_every_enemy_health_sources_preserve_beast_overrides(services, data_service):
    core = services.core
    for eid, raw in data_service.entities("敌人").items():
        spec = core.enemy._instance(eid, random.Random(9), instance_id="source-" + eid).combatant
        assert spec.attributes["血气上限"] == spec.attributes["气血上限"], eid
        assert spec.growth_base["血气上限"] == spec.growth_base["气血上限"], eid
        if raw["角色规则"] == "灵兽":
            assert spec.attributes["血气上限"] - spec.growth_base["血气上限"] == pytest.approx(raw["属性覆盖"]["血气上限"]), eid
