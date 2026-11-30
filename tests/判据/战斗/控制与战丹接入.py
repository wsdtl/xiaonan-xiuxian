"""判据 战斗-184｜控制与战丹接入

域：战斗
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证实际伤害、恢复、控制与战斗防失控底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import json


import random


from collections.abc import Mapping


from pathlib import Path


from plugins.xiuxian.game.core.combat.models import BattleContext, Fighter


COVERS = ('plugins/xiuxian/game/core/combat/', 'plugins/xiuxian/data/物品/内容/丹药/战丹/', 'plugins/xiuxian/data/战斗/内容/')


ALWAYS = False


ROOT = Path(__file__).resolve().parents[3]
_DATA = ROOT / "plugins" / "xiuxian" / "data"


def _walk(value):
    if isinstance(value, Mapping):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _walk(child)


def _pair(services):
    engine = services.core.combat._require_engine()
    def actor(uid, side):
        return Fighter(id=uid, name=uid, side=side, attributes={
            "血气上限": 1000, "神魂上限": 1000,
            "精神上限": 1000, "力量": 10, "防御": 0,
        }, health=1000, spirit=1000, soul=1000)
    source, target = actor("control-source", 0), actor("control-target", 1)
    context = BattleContext(random.Random(9), source, target, {}, engine=engine)
    context.left_team, context.right_team = [source], [target]
    context.rebuild_indexes()
    return engine, context, source, target


def test_all_formal_control_states_use_common_resistance(services):
    effects = []
    for root in (_DATA / "战斗/内容", _DATA / "物品/内容/丹药"):
        for path in root.rglob("*.json"):
            for node in _walk(json.loads(path.read_text(encoding="utf-8"))):
                if node.get("能力") == "添加状态" and (node["状态"].get("行动限制") or node["状态"].get("控制类型")):
                    assert node["状态"].get("是否控制") is True, path
                    effects.append((path, node))
    assert effects, "正式控制效果不能为空"
    for path, raw in effects:
        engine, context, source, target = _pair(services)
        effect = {"状态": raw["状态"]}
        target.attributes["控制抵抗率"] = 100
        assert not engine._ability_add_status(context, source, target, effect, 1), path
        assert not target.statuses, path
        source.attributes["控制命中率"] = 100
        target.attributes["韧性"] = 90
        assert engine._ability_add_status(context, source, target, effect, 1), path
        assert target.statuses[0].is_control and target.statuses[0].remaining_turns == 1, path
