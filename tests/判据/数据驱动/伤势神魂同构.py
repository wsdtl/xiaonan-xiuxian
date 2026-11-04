"""判据 数据驱动-015｜伤势神魂同构

域：数据驱动
规则来源：系统架构.md、微服务边界规范.md、data 组件说明与判据口径
判什么：长期伤势每一条血量伤害必须有同列表的神魂伤害同构。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：伤势神魂同构规则被违反，但当前检查未报错。
"""
from tests.支持.审查.数据驱动 import check_injury_soul_damage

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


def test_injury_soul_damage() -> None:
    failures = check_injury_soul_damage()
    assert not failures, _render_failures(failures)
