"""队列清理：丢掉 worker 还没取走的待处理项。

管理器和运行时各有一条 asyncio 队列，关闭时都要保证 `queue.join()` 不残留，
清理写法完全一样（`get_nowait` + `task_done` 循环到 `QueueEmpty`），所以放这里。
"""

from __future__ import annotations

import asyncio


def drop_pending(queue: "asyncio.Queue[object]") -> int:
    """清空队列并归还每个已出队项的 task 计数，返回丢掉的数量。"""

    dropped = 0
    while True:
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            return dropped
        queue.task_done()
        dropped += 1


__all__ = ["drop_pending"]
