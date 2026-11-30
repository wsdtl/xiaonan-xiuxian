"""判据 战斗-185｜公共控制分类

域：战斗
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证实际伤害、恢复、控制与战斗防失控底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import random


from plugins.xiuxian.game.core.combat.models import BattleContext, Fighter


COVERS = ('plugins/xiuxian/game/core/combat/',)


ALWAYS = False


def _team(services):
    engine = services.core.combat._require_engine()
    def unit(uid, side):
        return Fighter(id=uid, name=uid, side=side, attributes={
            "力量": 30, "攻击": 30, "普通攻击威力": 100,
            "血气上限": 1000, "神魂上限": 1000,
            "精神上限": 1000, "命中率": 10000, "闪避率": 0, "防御": 0,
        }, health=1000, soul=1000, spirit=1000)
    actor, ally, enemy = unit("controlled", 0), unit("original-ally", 0), unit("enemy", 1)
    context = BattleContext(random.Random(19), actor, enemy, {}, engine=engine)
    context.left_team, context.right_team = [actor, ally], [enemy]
    context.rebuild_indexes()
    return engine, context, actor, ally, enemy


def _add(engine, context, source, receiver, kind, **parameters):
    return engine._ability_add_status(context, source, receiver, {
        "状态": {"名称": kind, "控制类型": kind, "剩余行动": 2, **parameters},
    }, 1)


def test_anti_healing_limits_three_resources_but_not_shields(services):
    engine, context, actor, ally, enemy = _team(services)
    actor.health = actor.soul = actor.spirit = 500
    assert _add(engine, context, enemy, actor, "减疗", 效果={"受疗加成": -50})
    assert not engine._action_restricted(context, actor, "技能")
    recover = {"资源": "血气", "数值": 100}
    assert engine._ability_recover_resource(context, ally, actor, recover, 1)
    assert 500 < actor.health < 600
    before = actor.health
    assert _add(engine, context, enemy, actor, "禁疗")
    assert not engine._ability_recover_resource(context, ally, actor, recover, 1)
    assert actor.health == before
    for resource in ("精神", "神魂"):
        assert not engine._ability_recover_resource(context, ally, actor,
                                                   {"资源": resource, "数值": 100}, 1)
    assert actor.spirit == actor.soul == 500
    actor.attributes["护盾上限"] = 1000
    assert engine._ability_recover_resource(context, ally, actor,
                                           {"资源": "护盾", "数值": 100}, 1)
    assert actor.shield > 0
    actor.health = actor.soul = 0
    assert engine._ability_revive(context, ally, actor, {
        "血气百分比": 10, "精神百分比": 20,
        "目标": {"能力": "选择目标", "范围": "当前目标", "生存状态": "死亡"},
    }, 1)
    assert actor.alive and actor.health == actor.soul == 100 and actor.spirit == 200
