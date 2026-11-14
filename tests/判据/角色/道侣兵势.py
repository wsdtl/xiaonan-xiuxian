"""判据 角色-153｜道侣兵势

域：角色 / 道侣
规则来源：道侣与人物同构，装备武器的兵势必须带监听与初始计量，不能只挂一个占位壳
判什么：道侣战斗快照里的「兵势·武器」状态带满监听、来源是武器编号，且所有已设计武器都能绑出监听。
不判什么：不判升到第几档、第几轮触发。
覆盖：game/core/companion/service.py、data/物品/内容/武器/
反例：道侣面板写着兵势，战斗里计量永远不动。
"""

import asyncio
import uuid

from game.core.companion.service import _instance_value
from game.core.database import StateMutation, TransactionCommand

COVERS = ("game/core/companion/service.py", "data/物品/内容/武器/")
ALWAYS = False


def _seed(services, user: str, companion_id: str) -> None:
    definition = services.core.companion.definition(companion_id)
    instance = services.core.companion._new_instance(definition, None)
    value = _instance_value(instance, services.core.forging)
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                user,
                f"init-{companion_id}",
                "t",
                (
                    StateMutation(user, "companion_instance", definition.companion_id, value, 0),
                    StateMutation(user, "companion_active", "main", {"道侣编号": definition.companion_id}, 0),
                    StateMutation(
                        user,
                        "companion_relation",
                        definition.companion_id,
                        {
                            "当前好感": 100,
                            "首次圆满时间": None,
                            "首次邀约时间": "2026-01-01T00:00:00+00:00",
                            "赠礼累计": {},
                        },
                        0,
                    ),
                ),
                {},
            )
        )
    )


def test_companion_bingshi_has_listeners(services) -> None:
    user = f"companion-bingshi-{uuid.uuid4().hex}"
    _seed(services, user, "500011")
    spec = asyncio.run(services.core.companion.combatant(user))
    statuses = [value for value in spec.prepared_statuses if value.name.startswith("兵势·")]
    assert len(statuses) == 1, statuses
    status = statuses[0]
    assert status.name == "兵势·千年积木", status.name
    assert status.source == "710011", status.source
    assert len(status.listeners) >= 10, len(status.listeners)
    assert dict(status.metadata or {}).get("占位") != "是"


def test_every_designed_weapon_binds_companion_listeners(services, data_service) -> None:
    companion = services.core.companion
    for content_id, weapon in data_service.entities("武器").items():
        if weapon.get("占位"):
            continue
        statuses = companion._bingshi_statuses(content_id, weapon)
        assert len(statuses) == 1, content_id
        status = statuses[0]
        assert status.source == content_id
        assert len(status.listeners) >= 10, content_id
        assert any(
            effect.get("能力") == "修改构筑计量"
            for node in status.listeners
            for effect in node.get("效果") or ()
            if isinstance(effect, dict)
        ), content_id
