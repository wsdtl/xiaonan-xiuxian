"""判据 炼制-001｜定向水桶

域：炼制
规则来源：定向材料不设最低品级，按实际最低品级决定最终品级
判什么：炼丹与炼阵的定向材料取最低品级，不取最高。
不判什么：不判材料数量、辅材和最终效果。
覆盖：game/core/alchemy/service.py、game/core/formation/service.py。
反例：定向材料取最高品级或继续要求最低品级。
"""

from types import SimpleNamespace

import pytest

from game.core.alchemy import AlchemyError
from game.core.formation import FormationError

COVERS = ("game/core/alchemy/service.py", "game/core/formation/service.py")
ALWAYS = False


def test_alchemy_directed_grade_is_lowest(services) -> None:
    recipe = SimpleNamespace(
        materials=(
            {"编号": "210001"},
            {"类别": "灵植", "最低品级": "黄品"},
        )
    )
    entries = (
        SimpleNamespace(content_id="210001", grade_id="04"),
        SimpleNamespace(content_id="210001", grade_id="03"),
    )
    grade = services.core.alchemy._directed_grade(recipe, entries, "01")
    assert grade.name == "地品"


def test_alchemy_rejects_ungraded_directed_material(services) -> None:
    recipe = SimpleNamespace(materials=({"编号": "210001"},))
    entries = (SimpleNamespace(content_id="210001", grade_id=""),)
    with pytest.raises(AlchemyError):
        services.core.alchemy._directed_grade(recipe, entries, "01")


def test_formation_rejects_ungraded_core(services) -> None:
    raw = {"阵核": ["220032", "220086"]}
    entries = (SimpleNamespace(subcategory="灵矿", content_id="220032", grade_id=""),)
    with pytest.raises(FormationError):
        services.core.formation._directed_grade(raw, entries, "黄品")


def test_requirements_do_not_require_grade_for_directed_material(services) -> None:
    requirements = services.core.alchemy.requirements("120001", 1)
    directed = [value for value in requirements if value.item_id]
    assert directed
    assert all(value.minimum_grade_id == "" for value in directed)


def test_formation_requirements_do_not_require_target_grade(services) -> None:
    requirements = services.core.formation.requirements("530001", "黄品", 1)
    assert requirements
    assert all(value.minimum_grade_id == "" for value in requirements)


def test_formation_core_grade_is_lowest(services) -> None:
    raw = {"阵核": ["220032", "220086"]}
    entries = (
        SimpleNamespace(subcategory="灵矿", content_id="220032", grade_id="04"),
        SimpleNamespace(subcategory="灵矿", content_id="220086", grade_id="03"),
    )
    name = services.core.formation._directed_grade(raw, entries, "黄品")
    assert name == "地品"
