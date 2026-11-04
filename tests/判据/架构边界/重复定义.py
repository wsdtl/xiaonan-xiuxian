"""判据 架构边界-021｜重复定义

域：架构边界
规则来源：系统架构.md、微服务边界规范.md、data 组件说明与判据口径
判什么：同一模块不得重复定义同名顶层函数或类。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：重复定义规则被违反，但当前检查未报错。
"""
from tests.支持.审查.架构边界 import check_duplicate_definitions

COVERS = (
    "game/",
    "launch/",
    "message/",
    "data/",
    "系统架构.md",
    "微服务边界规范.md",
)
ALWAYS = False


def _render_failures(items):
    return [item.render() if hasattr(item, "render") else str(item) for item in items]


def test_duplicate_definitions() -> None:
    failures = check_duplicate_definitions()
    assert not failures, _render_failures(failures)
