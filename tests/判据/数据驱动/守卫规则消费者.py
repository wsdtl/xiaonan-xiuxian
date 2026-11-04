"""判据 数据驱动-010｜守卫规则消费者

域：数据驱动
规则来源：系统架构.md、微服务边界规范.md、data 组件说明与判据口径
判什么：状态守卫里的每条规则都要有人消费。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：守卫规则消费者规则被违反，但当前检查未报错。
"""
from tests.支持.审查.数据驱动 import check_guard_rules_have_consumers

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


def test_guard_rules_have_consumers() -> None:
    failures = check_guard_rules_have_consumers()
    assert not failures, _render_failures(failures)
