"""判据 迁移-036｜位置按钮

域：世界
规则来源：当前代码行为与该领域测试
判什么：位置面板只按可用功能出按钮。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：位置按钮规则被违反，但当前检查未报错。
"""

from __future__ import annotations

from game.core.world import LocationQuery


def _labels(services, location) -> set[str]:
    actions = services.features.weizhi.position_actions(location)
    return {action.label for action in actions}


def test_normal_location_has_gather_buttons(services) -> None:
    location = services.core.world.locate(LocationQuery(location_name="溪隐台"))
    labels = _labels(services, location)
    assert {"采药", "采矿"} <= labels


def test_special_location_has_no_gather_buttons(services) -> None:
    location = services.core.world.locate(LocationQuery(location_name="坐忘台"))
    labels = _labels(services, location)
    assert any("坐忘" in label for label in labels)
    assert "采药" not in labels
    assert "采矿" not in labels


def test_wild_has_no_location_buttons(services) -> None:
    location = services.core.world.locate(LocationQuery(xy=(0, 0)))
    assert _labels(services, location) == set()

COVERS = (
    "game/core/world/",
)
ALWAYS = False
