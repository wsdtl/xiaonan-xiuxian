"""判据 命令-101｜武器命令

域：命令
规则来源：装备/转赠武器命令必须能被真实路由注册
判什么：完整加载 game.cmd 后，装备武器与赠送武器都在注册表里。
不判什么：不判聊天端文案排版。
覆盖：见 COVERS。
反例：命令函数能 import，但路由注册时报缺字段。
"""
import game.cmd  # noqa: F401  # 触发组件路由注册
from game.cmd.command import registered_commands

COVERS = ("game/cmd/",)
ALWAYS = False


def test_weapon_commands_are_registered() -> None:
    names = {row[0] for row in registered_commands()}
    assert "装备武器" in names
    assert "赠送武器" in names
