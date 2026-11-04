"""判据 架构边界-026｜触发层访问核心

域：架构边界
规则来源：系统架构.md、微服务边界规范.md、data 组件说明与判据口径
判什么：触发层不得直接访问核心服务。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：触发层访问核心规则被违反，但当前检查未报错。
"""
from tests.支持.审查.架构边界 import check_cmd_core_access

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


def test_cmd_core_access() -> None:
    failures = check_cmd_core_access()
    assert not failures, _render_failures(failures)
