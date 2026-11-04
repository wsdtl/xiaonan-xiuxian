"""三件套边界：功法/真意/气机的根能力与固定属性白名单。"""

from pathlib import Path

import pytest

from game.core.combat import expand_build_section
from game.core.combat.builds import load_build_contracts
from game.core.data import JsonDataService


DATA_ROOT = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="module")
def data_service() -> JsonDataService:
    service = JsonDataService(DATA_ROOT)
    service.initialize(expand=expand_build_section)
    return service


def _walk(node: object):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _fixed_attributes(roots: list[dict]) -> set[str]:
    attributes: set[str] = set()
    for node in roots:
        if node.get("能力") == "固定属性加成":
            attributes |= set((node.get("属性") or {}).keys())
    return attributes


def test_three_piece_boundaries(data_service: JsonDataService) -> None:
    contracts = load_build_contracts(data_service)
    for section in ("功法", "真意", "气机"):
        contract = contracts[section]
        allowed_roots = set(contract.get("根能力") or ())
        fixed_rule = contract.get("固定属性") or {}
        allowed_attributes = set(fixed_rule.get("允许") or ())
        forbidden_attributes = set(fixed_rule.get("禁止") or ())
        banned_abilities = set(contract.get("禁用能力") or ())
        required_count = contract.get("能力数量")
        entities = data_service.entities(section)
        assert entities, section

        for content_id, raw in entities.items():
            roots = list(raw.get("能力") or ())
            kinds = [str(node.get("能力") or "") for node in roots]
            assert set(kinds) <= allowed_roots, (section, content_id, kinds)
            if contract.get("要求主动技能"):
                assert "主动技能" in kinds, (section, content_id)
            if required_count is not None:
                assert len(roots) == int(required_count), (section, content_id, kinds)

            attributes = _fixed_attributes(roots)
            if "允许" in fixed_rule:
                assert attributes <= allowed_attributes, (section, content_id, attributes)
            assert not (attributes & forbidden_attributes), (section, content_id, attributes)

            for node in _walk(raw):
                assert str(node.get("能力") or "") not in banned_abilities, (
                    section,
                    content_id,
                    node.get("能力"),
                )
