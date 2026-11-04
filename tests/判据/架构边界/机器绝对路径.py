"""判据 架构边界-023｜机器绝对路径

域：架构边界
规则来源：系统架构.md、微服务边界规范.md、data 组件说明与判据口径
判什么：源码里不得写死某一台机器的绝对路径。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：机器绝对路径规则被违反，但当前检查未报错。
"""
from tests.支持.审查.架构边界 import check_hardcoded_machine_paths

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


def test_hardcoded_machine_paths() -> None:
    failures = check_hardcoded_machine_paths()
    assert not failures, _render_failures(failures)
