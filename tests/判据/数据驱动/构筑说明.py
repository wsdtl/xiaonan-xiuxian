"""判据 数据驱动-020｜构筑说明

域：数据驱动
规则来源：系统架构.md、微服务边界规范.md、data 组件说明与判据口径
判什么：功法/真意/气机说明：单段定稿句式，来源、名称、总纲齐全。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：构筑说明规则被违反，但当前检查未报错。
"""
from tests.支持.审查.数据驱动 import check_build_descriptions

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


def test_build_descriptions() -> None:
    failures = check_build_descriptions()
    assert not failures, _render_failures(failures)
