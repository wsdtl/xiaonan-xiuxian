"""判据 启动契约-002｜服务接收者

域：启动契约
规则来源：game/app.py 的装配契约
判什么：捕获返回值形式的初始化，左侧变量必须与本段服务同名；接收者不能张冠李戴。
不判什么：不判服务内部实现，也不判未捕获返回值的初始化。
覆盖：见 COVERS。
反例：把 database.initialize() 的返回值赋给 world。
"""

from tests.支持.审查.启动契约 import check_receivers

COVERS = (
    "game/app.py",
    "game/startup/",
    "game/core/",
    "game/features/",
    "game/cmd/",
    "launch/",
)
ALWAYS = False


def test_startup_receivers() -> None:
    failures = check_receivers()
    assert not failures, failures
