"""判据 数据驱动-019｜状态名书脉

域：数据驱动
规则来源：系统架构.md、微服务边界规范.md、data 组件说明与判据口径
判什么：三类状态名必须以本书书名全称为前缀。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：状态名书脉规则被违反，但当前检查未报错。
"""
from tests.支持.审查.数据驱动 import check_build_status_names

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


def test_build_status_names() -> None:
    failures = check_build_status_names()
    assert not failures, _render_failures(failures)
