"""根事件生命周期；监听调度已迁移到事件窗口与联锁链。"""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator

from .models import BattleContext


class ChainRuntime:
    @contextmanager
    def root_chain(self, context: BattleContext) -> Iterator[None]:
        if context.chain_active:
            yield
            return
        context.chain_serial += 1
        context.chain_active = True
        context.chain_level = 1
        context.chain_counts.clear()
        context.chain_exhausted.clear()
        context.chain_source_counts.clear()
        try:
            yield
        finally:
            context.chain_active = False
            context.chain_level = 1
