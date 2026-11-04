"""判据 架构边界-002｜框架依赖

域：架构边界
规则来源：系统架构.md、微服务边界规范.md、data 组件说明与判据口径
判什么：框架层不得静态引用应用层。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：框架依赖规则被违反，但当前检查未报错。
"""
from tests.支持.审查.架构边界 import check_framework_dependency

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


def test_framework_dependency() -> None:
    failures = check_framework_dependency()
    assert not failures, _render_failures(failures)
