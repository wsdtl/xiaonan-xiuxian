"""判据 数据驱动-019｜状态名书脉

域：数据驱动
规则来源：文档/架构/系统架构.md、文档/架构/微服务边界规范.md、data 组件说明与判据口径
判什么：三类状态名必须以本书书名全称为前缀。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：状态名书脉规则被违反，但当前检查未报错。
占位期：三件套没有状态节点时显式 skip，不假装通过；内容重构出状态后自动恢复检查。
"""
import pytest

from tests.支持.审查.数据驱动 import DATA, check_build_status_names

COVERS = (
    "data/",
)
ALWAYS = False


def _render_failures(items):
    return [item.render() if hasattr(item, "render") else str(item) for item in items]


def _has_card_status_node() -> bool:
    for root in ("功法", "真意", "气机"):
        for path in (DATA / "战斗" / "内容" / root).rglob("*.json"):
            if '"状态"' in path.read_text(encoding="utf-8"):
                return True
    return False


def test_build_status_names() -> None:
    if not _has_card_status_node():
        pytest.skip("三件套占位卡没有状态节点；内容重构出状态后恢复检查")
    failures = check_build_status_names()
    assert not failures, _render_failures(failures)
