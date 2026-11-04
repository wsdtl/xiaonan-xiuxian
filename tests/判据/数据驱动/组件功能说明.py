"""判据 数据驱动-002｜组件功能说明

域：数据驱动
规则来源：文档/架构/系统架构.md、文档/架构/微服务边界规范.md、data 组件说明与判据口径
判什么：组件说明必须有 ## 功能，写成中文逻辑，不夹带代码。
边界：说明是对应代码与用户的双向契约——代码读到的键/行为要写进说明（由规则键判据反查），说明写的功能要有代码与入口判据消费（由数据集消费者/领域入口反查）；本判据只查说明形态，不替代两侧反查。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：组件说明没有功能段，或写成代码注释。
"""
from tests.支持.审查.数据驱动 import check_component_function_docs

COVERS = (
    "data/",
)
ALWAYS = False


def _render_failures(items):
    return [item.render() if hasattr(item, "render") else str(item) for item in items]


def test_component_function_docs() -> None:
    failures = check_component_function_docs()
    assert not failures, _render_failures(failures)
