"""通信适配器的最小生命周期和命令注册契约。"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from re import Pattern
from typing import Any

#: 命令可接受的文本形式：一条、多条列表或多条元组。
TextCommands = str | list[str] | tuple[str, ...]
#: 命令可接受的正则形式：一条、多条列表或多条元组。
RegexCommands = Pattern | list[Pattern] | tuple[Pattern, ...]


def normalize_text_commands(value: TextCommands) -> list[str]:
    """按声明顺序整理字符串命令。"""

    commands = list(value) if isinstance(value, (list, tuple)) else [value]
    if any(not isinstance(command, str) for command in commands):
        raise TypeError("fullmatch 和 command 注册器只支持字符串命令")
    return commands


def normalize_regex_commands(value: RegexCommands) -> list["Pattern"]:
    """按声明顺序整理正则命令。"""

    commands = list(value) if isinstance(value, (list, tuple)) else [value]
    if any(not isinstance(command, Pattern) for command in commands):
        raise TypeError("regex 注册器只支持 re.Pattern")
    return commands


class BaseAdapter(ABC):
    """通信或外部系统适配器基类。

    当前运行时由注册表启用 QQ WebSocket 和本地驱动。新增通信方式时只需实现
    这三个生命周期方法，再在注册表提供描述；挂载层不认识具体协议。
    """

    @staticmethod
    @abstractmethod
    async def run() -> None:
        """启动适配器，完成索引、队列和连接初始化。"""

    @staticmethod
    @abstractmethod
    async def dispatch(*args, **kwargs) -> Any:
        """接收并分发一份适配器输入。"""

    @staticmethod
    @abstractmethod
    async def shutdown() -> None:
        """关闭队列、连接和其他适配器资源。"""


class BaseMessageHandler(BaseAdapter):
    """消息处理器基类。

    这里的约束只作为消息型驱动器实现参考，不提供通用分发运行时。
    每个驱动器应该独立维护自己的 handler、dispatch、manager 和队列策略。

    业务回调可接收的公共上下文字段：
    - game_user_id: 触发消息的游戏账号主键。
    - message: command 模式下命令词之后的参数，其余模式为空。
    - manager: 框架公共回复器；它会按当前上下文选择真实驱动器。
    - cmd: 命令片段。
    - raw_message: 完整原始文本。
    - message_context: 显式消息上下文。
    - reply_target: 当前消息的默认回复目标。
    - match: regex 模式的完整消息命中对象，其余模式为 None。

    驱动器内部仍可直接使用自己的 manager，但业务回调只应使用上面的公共
    manager。驱动器回复器统一实现：
        async def send(message, is_log=True, request_id=None) -> bool
    """

    @staticmethod
    @abstractmethod
    def fullmatch(*args, **kwargs) -> Callable:
        """注册完整消息回调。"""

    @staticmethod
    @abstractmethod
    def command(*args, **kwargs) -> Callable:
        """注册命令词加参数回调。"""

    @staticmethod
    @abstractmethod
    def regex(*args, **kwargs) -> Callable:
        """注册完整消息正则回调。"""


def split_command(raw_message: str) -> tuple[str, str]:
    """按第一个空格拆出命令片段和业务参数文本。"""

    parts = raw_message.split(maxsplit=1)
    if len(parts) == 1:
        return raw_message, ""
    return parts[0], parts[1].strip()


def replace_owned(rules: list, rule: object) -> list:
    """同插件同模块注册的新规则替换旧的，其余原样保留、新规则追加在末尾。

    两个驱动器的规则对象都带 `metadata["plugin"]` 和 `func.__module__`，
    所以这一条去重逻辑可以共用。
    """

    owner = (
        rule.metadata.get("plugin"),  # type: ignore[attr-defined]
        rule.func.__module__,  # type: ignore[attr-defined]
    )
    return [
        value
        for value in rules
        if (value.metadata.get("plugin"), value.func.__module__) != owner
    ] + [rule]
