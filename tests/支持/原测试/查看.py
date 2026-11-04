"""查看判据共享的 inspect 入口。"""
from __future__ import annotations

import asyncio


def _inspect(services, query: str):
    return asyncio.run(services.features.chakan_wupin.inspect(query))
