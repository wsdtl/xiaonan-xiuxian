"""基础媒体消息：视频、音频、文件。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MEDIA_KINDS = frozenset({"video", "audio", "file"})


@dataclass(frozen=True)
class RawMedia:
    source: Any
    kind: str = "file"
    name: str = ""
    caption: str = ""

    def __post_init__(self) -> None:
        kind = str(self.kind or "file").strip().lower()
        if kind not in MEDIA_KINDS:
            raise ValueError(f"未知媒体类型：{kind}")
        if self.source is None:
            raise ValueError("媒体消息缺少内容")
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "name", str(self.name or ""))
        object.__setattr__(self, "caption", str(self.caption or ""))
