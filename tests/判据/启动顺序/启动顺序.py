"""判据 启动顺序-001｜启动顺序

域：启动顺序
规则来源：launch/lifespan 与 game/app 的装配顺序
判什么：驱动器启动时业务服务已经可用，业务回调时调度器已经运行。
不判什么：不判具体驱动器协议、网络连接与业务结算。
覆盖：见 COVERS。
反例：驱动器先 run，业务服务后装配。
"""
from tests.支持.审查.启动顺序 import main

COVERS = (
    "launch/",
    "game/app.py",
    "main.py",
)
ALWAYS = False


def test_startup_order() -> None:
    assert main() == 0
