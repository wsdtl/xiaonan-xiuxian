"""判据 启动契约-003｜装配顺序

域：启动契约
规则来源：game/app.py 的硬依赖顺序
判什么：组合根按依赖顺序创建服务，后置服务不能先于前置服务。
不判什么：不判运行期调用顺序，也不判服务数量。
覆盖：见 COVERS。
反例：combat 早于 formation 创建。
"""

from tests.支持.审查.启动契约 import check_order

COVERS = (
    "game/app.py",
    "game/startup/",
    "game/core/",
    "game/features/",
    "game/cmd/",
    "launch/",
)
ALWAYS = False


def test_startup_order() -> None:
    failures = check_order()
    assert not failures, failures
