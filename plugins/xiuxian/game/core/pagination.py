"""通用只读分页窗口；不负责抛领域错误。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PageWindow:
    requested: int
    current: int
    page_count: int
    page_size: int
    total: int
    start: int
    stop: int


def page_window(
    total: int, page: int, page_size: int, *, clamp: bool = False
) -> PageWindow:
    """计算分页窗口。

    total 已由调用方算好；clamp 为真时把超界页夹到末页，否则保留请求页，
    由调用方按自己的领域错误处理。页码至少为 1。
    """

    count = max(0, int(total))
    size = max(1, int(page_size))
    pages = max(1, (count + size - 1) // size)
    requested = max(1, int(page))
    current = min(requested, pages) if clamp else requested
    start = (current - 1) * size
    return PageWindow(
        requested, current, pages, size, count, start, min(count, start + size)
    )
