"""新消息体系的发送边界契约。

这里只有路由信封和发送结果，不提供段落、字段、主题、按钮构造器。
模板内部长什么样，由各模板目录自己决定。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ActionCall:
    """模板 call 指向的玩法动作；不含标签，标签由回复 md 提供。"""

    action_id: str
    data: str
    behavior: str = "callback"
    style: str = "secondary"
    permission: str = "everyone"
    specified_user_ids: tuple[str, ...] = ()
    reply: bool = False

    def __post_init__(self) -> None:
        if self.behavior not in {"link", "callback", "send", "fill"}:
            raise ValueError(f"未知发送动作行为：{self.behavior!r}")
        if self.style not in {"primary", "secondary"}:
            raise ValueError(f"未知发送动作样式：{self.style!r}")
        if self.permission not in {"specified", "admins", "everyone"}:
            raise ValueError(f"未知发送动作权限：{self.permission!r}")
        if not str(self.action_id or "").strip():
            raise ValueError("动作调用缺少 action_id")
        if not str(self.data or "").strip():
            raise ValueError("动作调用缺少 data")
        object.__setattr__(self, "specified_user_ids", tuple(self.specified_user_ids))


@dataclass(frozen=True)
class SendAction:
    """交给驱动器的底部动作；不是模板内部的按钮构造器。"""

    action_id: str
    label: str
    data: str
    behavior: str = "callback"
    style: str = "primary"
    permission: str = "everyone"
    specified_user_ids: tuple[str, ...] = ()
    reply: bool = False
    visited_label: str = ""

    def __post_init__(self) -> None:
        if self.behavior not in {"link", "callback", "send", "fill"}:
            raise ValueError(f"未知发送动作行为：{self.behavior!r}")
        if self.style not in {"primary", "secondary"}:
            raise ValueError(f"未知发送动作样式：{self.style!r}")
        if self.permission not in {"specified", "admins", "everyone"}:
            raise ValueError(f"未知发送动作权限：{self.permission!r}")
        if not str(self.action_id or "").strip():
            raise ValueError("发送动作缺少 action_id")
        if not str(self.label or "").strip():
            raise ValueError("发送动作缺少 label")
        if not str(self.data or "").strip():
            raise ValueError("发送动作缺少 data")
        object.__setattr__(self, "specified_user_ids", tuple(self.specified_user_ids))


@dataclass(frozen=True)
class Header:
    """消息头部行：before / code / after 三段，排版只在这里生成。

    过滤空段（含只有空白的段）后用两个空格拼接；enabled=False 或三段全空时
    不出头。构造时按展示字段归一化（转字符串并去首尾空白），所以头部行不会
    产生前导/尾随空格。字段顺序与默认值是冻结接口。
    """

    enabled: bool = True
    before: str = ""
    code: str = ""
    after: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "enabled", bool(self.enabled))
        object.__setattr__(self, "before", str(self.before or "").strip())
        object.__setattr__(self, "code", str(self.code or "").strip())
        object.__setattr__(self, "after", str(self.after or "").strip())

    @property
    def line(self) -> str:
        """头部行文本；不出头时是空串，调用方直接判断真值即可。"""

        if not self.enabled:
            return ""
        parts = (self.before, self.code, self.after)
        return "  ".join(part for part in parts if part)


@dataclass(frozen=True)
class RenderedTemplate:
    """模板渲染后的富文本结果，交给驱动器投影。"""

    markdown: str
    actions: tuple[SendAction, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "markdown", str(self.markdown or ""))
        object.__setattr__(self, "actions", tuple(self.actions))


@dataclass(frozen=True)
class RenderedMessage:
    """供本地驱动、事件快照和调试工具读取的投影结果。"""

    kind: str
    content: str = ""
    image: Any = None
    actions: tuple[SendAction, ...] = ()

    def __post_init__(self) -> None:
        kind = str(self.kind or "").strip().lower()
        if kind not in {"markdown", "text", "image", "media"}:
            raise ValueError(f"未知渲染类型：{kind}")
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "content", str(self.content or ""))
        object.__setattr__(self, "actions", tuple(self.actions))
