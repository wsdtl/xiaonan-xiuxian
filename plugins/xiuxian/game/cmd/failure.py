"""兼容旧导入：命令失败基类已移到 game.failure。"""

from ..failure import Failure

__all__ = ["Failure"]
