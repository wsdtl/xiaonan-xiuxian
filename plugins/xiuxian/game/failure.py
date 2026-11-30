"""命令失败的基类：错误类自己提供一行原因。"""

from __future__ import annotations


class Failure(Exception):
    def text(self) -> str:
        raise NotImplementedError
