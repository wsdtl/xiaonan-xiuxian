"""判据 战斗-130｜来源能力边界

域：战斗
规则来源：功法只出固定/主动/应对，真意只出应式，物品与外部系统只出固定/常驻/链外
判什么：来源边界审计接受合法节点，拒绝越界主动技能。
不判什么：不判链结算。
覆盖：data/战斗/规则/战斗能力边界.json、game/core/combat/boundaries.py。
反例：武器携带主动技能仍能启动。
"""

from types import SimpleNamespace

import pytest

from game.core.combat.boundaries import BoundaryError, audit_source_boundaries

COVERS = ("data/战斗/规则/战斗能力边界.json", "game/core/combat/boundaries.py")
ALWAYS = False


def _entity(section, value):
    return SimpleNamespace(
        section=section, value=value, source_file="测试.json", entity_id="1"
    )


def test_source_boundaries_cover_all_data(data_service) -> None:
    audit_source_boundaries(
        data_service.numbered_entities(),
        data_service.dataset("战斗规则")["战斗能力边界"],
    )


def test_source_boundaries_accept_valid_and_reject_active_item() -> None:
    mapping = {
        "来源": {"武器": {"允许": ["固定加成"], "禁止": ["主动", "应对", "应式"]}}
    }
    audit_source_boundaries(
        [_entity("武器", {"能力": "固定属性加成", "属性": {}})],
        mapping,
    )
    with pytest.raises(BoundaryError):
        audit_source_boundaries(
            [_entity("武器", {"能力": "主动技能", "响应ID": 1})],
            mapping,
        )
