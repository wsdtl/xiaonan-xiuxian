"""判据 启动契约-004｜兼容助手已删除

域：启动契约
规则来源：项目无兼容重构口径
判什么：组合根里不保留旧兼容助手/旧装配入口。
不判什么：不判业务服务内部是否保留旧字段。
覆盖：见 COVERS。
反例：app.py 重新引入旧的兼容 helper。
"""

from tests.支持.审查.启动契约 import check_helper_removed

COVERS = (
    "game/app.py",
    "game/startup/",
    "game/core/",
    "game/features/",
    "game/cmd/",
    "launch/",
)
ALWAYS = False


def test_startup_helper_removed() -> None:
    failures = check_helper_removed()
    assert not failures, failures
