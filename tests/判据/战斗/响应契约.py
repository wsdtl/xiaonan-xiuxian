"""判据 战斗-129｜响应声明启动审计

域：战斗
规则来源：旧即时监听已删除，所有监听与主动技能必须带响应ID和响应方式
判什么：启动审计接受完整声明，拒绝缺响应ID、非法响应方式、旧响应等级/结算阶段。
不判什么：不判实际链结算。
覆盖：game/core/combat/response_contract.py。
反例：监听没有响应ID仍能启动。
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from game.core.combat.response_contract import (
    ResponseContractError,
    audit_capability_declarations,
    audit_response_contract,
)

COVERS = ("game/core/combat/response_contract.py",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def _entity(value, section="功法"):
    return SimpleNamespace(
        value=value, source_file="测试.json", entity_id="1", section=section
    )


def test_audit_accepts_complete_declaration() -> None:
    counts = audit_response_contract(
        [
            _entity(
                {
                    "能力": "监听事件",
                    "响应ID": 1,
                    "响应方式": "事件窗口",
                    "事件": "行动开始",
                    "效果": [],
                }
            ),
            _entity(
                {
                    "能力": "主动技能",
                    "响应ID": 2,
                    "效果": [],
                }
            ),
        ]
    )
    assert counts == {"监听事件": 1, "主动技能": 1}


def test_audit_rejects_missing_or_legacy_declaration() -> None:
    with pytest.raises(ResponseContractError):
        audit_response_contract(
            [_entity({"能力": "监听事件", "响应方式": "事件窗口", "事件": "行动开始"})]
        )
    with pytest.raises(ResponseContractError):
        audit_response_contract(
            [
                _entity(
                    {
                        "能力": "监听事件",
                        "响应ID": 1,
                        "响应方式": "未知",
                        "事件": "行动开始",
                    }
                )
            ]
        )
    with pytest.raises(ResponseContractError):
        audit_response_contract(
            [
                _entity(
                    {
                        "能力": "监听事件",
                        "响应ID": 1,
                        "响应方式": "事件窗口",
                        "响应等级": "随时点",
                        "事件": "行动开始",
                    }
                )
            ]
        )


def test_war_pill_listener_does_not_require_response_id() -> None:
    counts = audit_response_contract(
        [
            _entity(
                {
                    "使用效果": {
                        "类型": "寄存战丹",
                        "监听": [
                            {
                                "能力": "监听事件",
                                "事件": "受到致命伤害",
                                "效果": [],
                            }
                        ],
                    }
                },
                section="丹药",
            )
        ]
    )
    assert counts == {"监听事件": 1, "主动技能": 0}


def test_invalid_extreme_marker_rejected() -> None:
    with pytest.raises(ResponseContractError):
        audit_response_contract(
            [
                _entity(
                    {
                        "能力": "监听事件",
                        "响应ID": 1,
                        "响应方式": "事件窗口",
                        "极": "极极",
                        "事件": "行动开始",
                    }
                )
            ]
        )


def test_listener_and_active_support_extreme_field() -> None:
    raw = json.loads(
        (ROOT / "data/战斗/定义/原子能力.json").read_text(encoding="utf-8")
    )
    assert "极" in raw["监听事件"]["字段"]
    assert "极" in raw["主动技能"]["字段"]


def test_response_contract_covers_all_data(data_service) -> None:
    counts = audit_response_contract(data_service.numbered_entities())
    assert counts == {"监听事件": 1102, "主动技能": 330}


def test_true_intent_cannot_carry_active_skill() -> None:
    with pytest.raises(ResponseContractError):
        audit_capability_declarations(
            [
                _entity(
                    {"能力": "主动技能", "响应ID": 1, "效果": []},
                    section="真意",
                )
            ]
        )


def test_capability_declaration_audit_counts(data_service) -> None:
    counts = audit_capability_declarations(data_service.numbered_entities())
    assert counts["主动"] == 330
    assert counts["应对"] == 150
    assert counts["应式"] == 294


def test_internal_source_cannot_use_result_window() -> None:
    with pytest.raises(ResponseContractError):
        audit_response_contract(
            [
                _entity(
                    {
                        "能力": "监听事件",
                        "响应ID": 1,
                        "响应方式": "结果窗口",
                        "事件": "行动开始",
                    },
                    section="武器",
                )
            ]
        )


def test_item_sources_cannot_carry_active_skill() -> None:
    with pytest.raises(ResponseContractError):
        audit_response_contract(
            [
                _entity(
                    {"能力": "主动技能", "响应ID": 1, "效果": []},
                    section="武器",
                )
            ]
        )
