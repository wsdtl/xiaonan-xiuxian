"""判据 角色-108｜道侣战斗

域：角色
规则来源：阿咸、丽雅的道侣实例能直接进入战斗快照
判什么：两名真实准备的道侣都有 6+6 构筑、武器与兵势完整。
不判什么：不判胜负与具体伤害。
覆盖：见 COVERS。
反例：道侣只能查看，不能进战斗。
"""

import asyncio

from game.core.companion.service import _instance_value
from game.core.database import StateMutation, TransactionCommand

COVERS = ("game/core/companion/",)
ALWAYS = False


def _seed(services, game_user_id: str, companion_id: str) -> None:
    definition = services.core.companion.definition(companion_id)
    instance = services.core.companion._new_instance(definition, None)
    value = _instance_value(instance, services.core.forging)
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                game_user_id,
                f"companion-init-{companion_id }",
                "测试道侣",
                (
                    StateMutation(
                        game_user_id,
                        "companion_instance",
                        definition.companion_id,
                        value,
                        0,
                    ),
                    StateMutation(
                        game_user_id,
                        "companion_active",
                        "main",
                        {"道侣编号": definition.companion_id},
                        0,
                    ),
                    StateMutation(
                        game_user_id,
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


def test_companion_combat_snapshot(services) -> None:
    for companion_id in ("500001", "500002"):
        game_user_id = f"companion-combat-{companion_id }"
        _seed(services, game_user_id, companion_id)
        spec = asyncio.run(services.core.companion.combatant(game_user_id))
        assert spec is not None, companion_id
        assert len(spec.build) == 12, companion_id
        assert spec.attack_ratio > 0, companion_id
        assert spec.soul_ratio >= 0, companion_id
        assert any(
            status.name.startswith("兵势") for status in spec.prepared_statuses
        ), companion_id
