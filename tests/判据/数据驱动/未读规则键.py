"""判据 数据驱动-007｜未读规则键

域：数据驱动
规则来源：文档/架构/系统架构.md、文档/架构/微服务边界规范.md、data 组件说明与判据口径
判什么：规则文件里不得留下没人读的键；非池数据集必须有代码消费者。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：规则键没人读，或非池数据集没人消费。
"""
from tests.支持.审查.数据驱动 import (
    _game_source,
    check_dataset_consumers,
    check_unread_rule_keys,
)

COVERS = (
    "data/",
    "game/",
)
ALWAYS = False


def _render_failures(items):
    return [item.render() if hasattr(item, "render") else str(item) for item in items]


def test_unread_rule_keys() -> None:
    failures = check_unread_rule_keys(_game_source())
    assert not failures, _render_failures(failures)


def test_dataset_consumers() -> None:
    failures = check_dataset_consumers(_game_source())
    assert not failures, _render_failures(failures)
