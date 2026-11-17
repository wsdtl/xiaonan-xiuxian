"""根事件生命周期；监听调度已迁移到事件窗口与联锁链。"""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator

from .models import BattleContext


class ChainRuntime:
    @contextmanager
    def response_root(self, context: BattleContext, *, independent: bool = False,
                      root_id: int = 0) -> Iterator[int]:
        """进入或恢复根链；应对使用独立根，退出始终恢复父根及其次数表。"""
        if not independent and (not root_id or root_id == context.current_root_chain_id) and context.current_root_chain_id:
            yield context.current_root_chain_id
            return
        previous = (context.current_root_chain_id, context.response_chain_counts,
                    context.response_chain_source_counts)
        saved_batch = context.isolate_result_batch() if independent else None
        try:
            if root_id and root_id in context.root_chains:
                context.current_root_chain_id = root_id
            else:
                root_id = self._new_chain_root(context)
            root = context.root_chains[root_id]
            context.response_chain_counts = root.trigger_counts
            context.response_chain_source_counts = root.source_counts
            context.listener_budget_version += 1
            yield root_id
        finally:
            if saved_batch is not None:
                context.restore_result_batch(saved_batch)
            (context.current_root_chain_id, context.response_chain_counts,
             context.response_chain_source_counts) = previous
            context.listener_budget_version += 1

    @contextmanager
    def root_chain(self, context: BattleContext) -> Iterator[None]:
        if context.chain_active:
            yield
            return
        context.chain_serial += 1
        context.chain_active = True
        try:
            with self.response_root(context):
                yield
        finally:
            context.chain_active = False
