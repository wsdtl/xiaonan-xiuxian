"""判据 启动契约-001｜启动播报

域：启动契约
规则来源：game/app.py 的启动装配与播报约定
判什么：每个核心服务初始化后必须打印一条启动播报，且播报内容与装配契约一致。
不判什么：不判播报文案的文学性，也不判服务内部业务。
覆盖：见 COVERS。
反例：新增服务初始化成功但没有任何启动播报。
"""

from tests.支持.审查.启动契约 import check_logging

COVERS = (
    "game/app.py",
    "game/startup/",
    "game/core/",
    "game/features/",
    "game/cmd/",
    "launch/",
)
ALWAYS = False


def test_startup_logging() -> None:
    failures = check_logging()
    assert not failures, failures
