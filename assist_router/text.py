"""辅助路由的文本归一化。"""

from __future__ import annotations

import re

_SPACE = re.compile(r"\s+")
_CQ = re.compile(r"\[CQ:[^\]]*\]")


def normalize_text(text: str) -> str:
    """去掉 CQ 码并压缩空白；官方 WS 与旧文本都走这一口。"""

    cleaned = _CQ.sub(" ", str(text or ""))
    return _SPACE.sub(" ", cleaned).strip()


__all__ = ["normalize_text"]
