"""基础图片消息。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RawImage:
    image: Any
    caption: str = ""

    def __post_init__(self) -> None:
        if self.image is None:
            raise ValueError("图片消息缺少图片")
        object.__setattr__(self, "caption", str(self.caption or ""))
