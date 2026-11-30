"""基础文本消息。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RawText:
    content: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "content", str(self.content or ""))
        if not self.content.strip():
            raise ValueError("文本消息不能为空")
