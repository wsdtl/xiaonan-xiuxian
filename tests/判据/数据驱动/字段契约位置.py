"""判据 数据驱动-006｜字段契约位置

域：数据驱动
规则来源：系统架构.md、微服务边界规范.md、data 组件说明与判据口径
判什么：字段契约必须住在定义或规则，不得混进内容与展示。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：字段契约位置规则被违反，但当前检查未报错。
"""
from tests.支持.审查.数据驱动 import check_contract_placement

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


def test_contract_placement() -> None:
    failures = check_contract_placement()
    assert not failures, _render_failures(failures)
