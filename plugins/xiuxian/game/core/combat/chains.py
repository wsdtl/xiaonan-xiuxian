"""根事件生命周期；监听由事件窗口与连锁调度。"""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator, Mapping, Sequence

from .models import BattleContext
from .response_chain import ResponseChain, ResponseEntry, ResponseWindow, RootChain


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

    @staticmethod
    def _new_chain_root(context: BattleContext) -> int:
        context.chain_root_serial += 1
        context.current_root_chain_id = context.chain_root_serial
        context.root_chains[context.current_root_chain_id] = RootChain(
            context.current_root_chain_id
        )
        return context.current_root_chain_id

    @staticmethod
    def _register_chain(context: BattleContext, chain: ResponseChain) -> None:
        root = context.root_chains.get(chain.root_id)
        if root is None:
            root = RootChain(chain.root_id)
            context.root_chains[chain.root_id] = root
        if context.current_chain is not None:
            chain.parent_window_id = context.current_chain.window_id
        root.add_window(chain)

    @staticmethod
    def _bind_chain_state(context: BattleContext, link: object) -> None:
        context.current_chain_state = dict(getattr(link, "input_state", {}) or {})
        context.current_chain_state["链节"] = link.number

    @staticmethod
    def _release_completed_roots(context: BattleContext) -> None:
        """在行动收尾后释放无待结算引用的根；战报保留事件里的根编号。"""

        if (
            context.current_root_chain_id
            or context.pending_results
            or context.pending_extreme_responses
            or context._atom_batch_depth
        ):
            return
        context.root_chains.clear()

    def _resolve_response_window(
        self,
        context: BattleContext,
        window: str,
        entries: Sequence[ResponseEntry],
        facts: Mapping[str, object],
    ) -> None:
        """按本窗口事实准入响应，逆序结算，退出时恢复调用处上下文。"""

        root_id = context.current_root_chain_id or self._new_chain_root(context)
        chain = ResponseChain(context.rng, root_id=root_id, window=window)
        self._register_chain(context, chain)
        ordered = ResponseWindow(context.rng).order(entries)
        previous_order = context.current_response_order
        context.current_response_order = ",".join(entry.entry_id for entry in ordered)
        try:
            for entry in ordered:
                if not chain.activate(entry, state=facts) and chain.sealed:
                    break
            previous = (
                context.current_chain,
                context.current_chain_state,
                context.current_chain_window,
            )
            context.current_chain = chain
            context.current_chain_window = window
            try:
                chain.resolve(
                    before_link=lambda link: self._bind_chain_state(context, link),
                    on_skip=lambda link: self._record_response_skip(context, link),
                )
            finally:
                (
                    context.current_chain,
                    context.current_chain_state,
                    context.current_chain_window,
                ) = previous
        finally:
            context.current_response_order = previous_order
