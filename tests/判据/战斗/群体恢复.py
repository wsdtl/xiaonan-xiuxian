"""判据 战斗-169｜群体恢复

域：战斗 / 内容
规则来源：治疗与伤害共用同一套目标上限与衰减，另有跨目标总量上限（文档/设计/群体伤害.md 五）
判什么：真实功法里的己方群选恢复声明了最多目标、衰减与总量上限；卡面写出三者和每目标代价；总量上限真的跨目标生效。
不判什么：不判护盾单独一档的平衡数值。
覆盖：game/core/combat/card_text.py、data/战斗/内容/功法/、data/战斗/定义/原子能力.json
反例：三个目标各吃满 15 点，或卡面只写恢复量。
"""
import json
import random
from collections.abc import Mapping
from pathlib import Path

from game.core.combat.card_text import CardText
from game.core.combat.models import BattleContext, Fighter

COVERS = (
    "game/core/combat/card_text.py",
    "data/战斗/内容/功法/",
    "data/战斗/定义/原子能力.json",
)
ALWAYS = False
ROOT = Path("data/战斗/内容/功法")


def _walk(node):
    if isinstance(node, Mapping):
        yield node
        for child in node.values():
            yield from _walk(child)
    elif isinstance(node, (list, tuple)):
        for child in node:
            yield from _walk(child)


def _group_recovery_nodes():
    nodes = []
    for path in sorted(ROOT.rglob("*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        for node in _walk(body):
            if node.get("能力") != "恢复资源":
                continue
            target = node.get("目标")
            if isinstance(target, Mapping) and target.get("选择全部"):
                nodes.append((path, node))
    return nodes


def test_group_recovery_content_declares_caps() -> None:
    nodes = _group_recovery_nodes()
    assert nodes, "没有群体恢复内容"
    for path, node in nodes:
        assert int(node.get("最多目标", 0) or 0) > 0, path.name
        assert float(node.get("群体衰减", 1.0) or 1.0) < 1.0, path.name
        assert float(node.get("总量上限", 0) or 0) > 0, path.name


def test_group_recovery_card_text_states_limits(data_service) -> None:
    card = data_service.entity("功法", "400502")
    body = "\n".join(CardText(card).body())
    line = next(row for row in body.splitlines() if "恢复" in row and "血气" in row)
    assert "最多3个目标" in line, line
    assert "第2个起每目标×0.7" in line, line
    assert "总量上限30" in line, line
    header = next(row for row in body.splitlines() if row.startswith("①"))
    assert "耗神10" in header, header
    assert "每目标2×3" in header, header


def test_group_recovery_total_cap_across_targets(services, data_service) -> None:
    engine = services.core.combat._require_engine()
    card = data_service.entity("功法", "400502")
    effect = next(
        node
        for node in _walk(card["能力"])
        if node.get("能力") == "恢复资源" and node.get("资源") == "血气"
    )
    actor = Fighter(
        id="healer",
        name="医者",
        side=0,
        attributes={"血气上限": 1000},
        health=500,
        spirit=1000,
        soul=1000,
    )
    allies = [
        Fighter(
            id=f"ally-{index}",
            name=f"友{index}",
            side=0,
            attributes={"血气上限": 1000},
            health=500,
            spirit=1000,
            soul=1000,
        )
        for index in range(2)
    ]
    enemy = Fighter(
        id="enemy",
        name="敌",
        side=1,
        attributes={"血气上限": 1000},
        health=1000,
        spirit=1000,
        soul=1000,
    )
    context = BattleContext(random.Random(1), actor, enemy, {}, engine=engine)
    context.left_team = [actor, *allies]
    context.right_team = [enemy]
    context.fighter_order = {
        fighter.id: index
        for index, fighter in enumerate([actor, *allies, enemy])
    }
    assert engine._ability_recover_resource(context, actor, actor, effect, 1.0)
    gained = [fighter.health - 500.0 for fighter in [actor, *allies]]
    assert gained == [15.0, 10.5, 4.5], gained
    assert sum(gained) == 30.0
