"""判据 战斗-168｜群体控制

域：战斗 / 内容
规则来源：控制与伤害共用同一套目标上限与衰减（文档/设计/群体伤害.md 五）
判什么：真实功法里有带控制的敌方群选节点；持续时间按群体衰减递减；卡面写出目标数、衰减与控制。
不判什么：不判控制命中率、控制抵抗率与同时承受控制上限的实际对抗。
覆盖：game/core/combat/card_text.py、data/战斗/内容/功法/、data/战斗/定义/原子能力.json
反例：群体控制只落在第一个目标，或卡面不写衰减。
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


def _control_nodes():
    nodes = []
    for path in sorted(ROOT.rglob("*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        for node in _walk(body):
            holder = node.get("状态")
            if (
                node.get("能力") == "添加状态"
                and isinstance(holder, Mapping)
                and holder.get("是否控制")
            ):
                nodes.append((path, node, holder))
    return nodes


def test_control_content_declares_group_limits(data_service) -> None:
    nodes = _control_nodes()
    assert nodes, "没有带控制的添加状态内容"
    for path, node, holder in nodes:
        assert holder.get("控制类型") in data_service.dataset("战斗规则")["行动"]["公共控制"], (path.name, holder.get("名称"))
        target = node.get("目标")
        if isinstance(target, Mapping) and target.get("选择全部"):
            assert int(node.get("最多目标", 0) or 0) > 0, (path.name, holder.get("名称"))
            assert float(node.get("群体衰减", 1.0) or 1.0) < 1.0, (
                path.name,
                holder.get("名称"),
            )


def test_control_card_text_states_limits(data_service) -> None:
    card = data_service.entity("功法", "400401")
    body = "\n".join(CardText(card, data_service.dataset("战斗规则")["行动"]["公共控制"]).body())
    line = next(row for row in body.splitlines() if "沉默" in row)
    assert "最多2个目标" in line, line
    assert "第2个起持续×0.5" in line, line
    assert "控制" in line, line
    assert "禁止技能" in line, line


def test_control_duration_falls_off(services, data_service) -> None:
    engine = services.core.combat._require_engine()
    card = data_service.entity("功法", "400401")
    effect = next(
        node
        for node in _walk(card["能力"])
        if node.get("能力") == "添加状态"
        and isinstance(node.get("状态"), Mapping)
        and node["状态"].get("是否控制")
    )
    actor = Fighter(
        id="caster",
        name="蛊师",
        side=0,
        attributes={"气血上限": 1000},
        health=1000,
        spirit=1000,
        soul=1000,
    )
    targets = [
        Fighter(
            id=f"target-{index}",
            name=f"靶{index}",
            side=1,
            attributes={"气血上限": 1000},
            health=1000,
            spirit=1000,
            soul=1000,
        )
        for index in range(2)
    ]
    context = BattleContext(random.Random(1), actor, targets[0], {}, engine=engine)
    context.left_team = [actor]
    context.right_team = targets
    context.fighter_order = {
        fighter.id: index for index, fighter in enumerate([actor, *targets])
    }
    assert engine._ability_add_status(context, actor, targets[0], effect, 1.0)
    durations = [
        next(
            status.remaining_turns
            for status in target.statuses
            if status.name == "沉默"
        )
        for target in targets
    ]
    assert durations == [2, 1]
