"""连锁最小内核。

只负责“响应窗口、链节、先发后置、响应ID、封链、取消”的纯运行时；
不读取卡牌、不执行伤害、不依赖战斗上下文。机制参考游戏王「连锁（Chain）」。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Protocol
import random

MIN_RESPONSE_ID = 1
MAX_RESPONSE_ID = 99999
MAX_CHAIN_LINKS = 99


class ResponseChainError(ValueError):
    """连锁状态非法。"""


class ResponseProvider(Protocol):
    """把合并结果事件翻译成候选响应条目。"""

    def entries_for(
        self, context: object, merged: Mapping[str, object]
    ) -> Iterable["ResponseEntry"]: ...


@dataclass
class ResponseEntry:
    """一个可响应条目。

    resolve 只会在链结算时调用，不会在 activate 时调用。
    """

    entry_id: str
    owner_id: str
    response_id: int
    name: str
    resolve: Callable[[], None]
    can_be_responded: bool = True
    seals_chain: bool = False
    #: 结算前的目标合法性检查；目标死亡/离场时返回 False，链节跳过效果。
    available: Callable[[], bool] | None = None
    metadata: Mapping[str, object] = field(default_factory=dict)
    #: 通过链结构检查之后才正式占用发动名额；拒绝不封链。
    on_activate: Callable[[], bool] | None = None
    #: 链尾的只读确定性检查；与结算时可能含概率的 available 分离。
    tail_available: Callable[[], bool] | None = None

    def __post_init__(self) -> None:
        if not str(self.entry_id).strip():
            raise ResponseChainError("响应条目必须有 entry_id")
        if not str(self.owner_id).strip():
            raise ResponseChainError(f"{self.entry_id} 缺少 owner_id")
        if not str(self.name).strip():
            raise ResponseChainError(f"{self.entry_id} 缺少名称")
        if not callable(self.resolve):
            raise ResponseChainError(f"{self.entry_id}.resolve 必须可调用")
        if self.available is not None and not callable(self.available):
            raise ResponseChainError(f"{self.entry_id}.available 必须可调用")
        for label, callback in (("on_activate", self.on_activate), ("tail_available", self.tail_available)):
            if callback is not None and not callable(callback):
                raise ResponseChainError(f"{self.entry_id}.{label} 必须可调用")
        if not MIN_RESPONSE_ID <= int(self.response_id) <= MAX_RESPONSE_ID:
            raise ResponseChainError(f"{self.entry_id} 响应ID越界:{self.response_id}")


@dataclass
class ChainLink:
    number: int
    entry: ResponseEntry
    #: 激活时绑定的链尾；入链时只认当前 tail。
    parent: int = 0
    #: 激活时的状态快照；供战报与链尾状态检查。
    input_state: Mapping[str, object] = field(default_factory=dict)
    cancelled: bool = False


@dataclass
class RootChain:
    """一次主行动/独立触发的根链分组。

    根链不改变各窗口链的结算顺序；它记录同一根下有哪些窗口链，
    让“根”与“窗口”不再是隐含概念。
    """

    root_id: int
    windows: list[ResponseChain] = field(default_factory=list)
    trigger_counts: dict = field(default_factory=dict)
    source_counts: dict = field(default_factory=dict)

    def add_window(self, chain: ResponseChain) -> None:
        if chain.root_id != self.root_id:
            raise ResponseChainError(
                f"窗口链根编号 {chain.root_id} 与根链 {self.root_id} 不一致"
            )
        chain.window_id = f"{self.root_id}:{len(self.windows) + 1}"
        self.windows.append(chain)


@dataclass(frozen=True)
class MergedResult:
    """同一事件多个原子结果合并后的结果包。"""

    event_key: str
    atom_results: tuple[Mapping[str, object], ...]

    def __post_init__(self) -> None:
        if not str(self.event_key).strip():
            raise ResponseChainError("合并结果必须有 event_key")


class ResponseWindow:
    """同一响应窗口的条目排序。

    响应ID小号先；同ID随机。排序只决定谁先获得响应权，
    不决定链节结算顺序。
    """

    def __init__(self, rng: random.Random) -> None:
        self._rng = rng

    def order(self, entries: Iterable[ResponseEntry]) -> tuple[ResponseEntry, ...]:
        groups: dict[int, list[ResponseEntry]] = {}
        for entry in entries:
            groups.setdefault(int(entry.response_id), []).append(entry)
        ordered: list[ResponseEntry] = []
        for response_id in sorted(groups):
            group = list(groups[response_id])
            self._rng.shuffle(group)
            ordered.extend(group)
        return tuple(ordered)


class ResponseChain:
    """一条连锁。

    activate 只入链；resolve 才按后加入先结算执行。
    """

    def __init__(
        self,
        rng: random.Random,
        *,
        max_links: int = MAX_CHAIN_LINKS,
        root_id: int = 0,
        window: str = "",
    ) -> None:
        if max_links < 1:
            raise ResponseChainError("max_links 必须 >= 1")
        self._rng = rng
        self._max_links = int(max_links)
        self.root_id = int(root_id)
        self.window = str(window)
        self.window_id = ""
        self.parent_window_id = ""
        self._links: list[ChainLink] = []
        self._sealed = False
        self._resolved = False

    @property
    def links(self) -> tuple[ChainLink, ...]:
        return tuple(self._links)

    @property
    def tail(self) -> ChainLink | None:
        return self._links[-1] if self._links else None

    @property
    def sealed(self) -> bool:
        return self._sealed

    @property
    def resolved(self) -> bool:
        return self._resolved

    def seal(self) -> None:
        self._sealed = True

    def activate(
        self, entry: ResponseEntry, *, state: Mapping[str, object] | None = None
    ) -> bool:
        if self._resolved:
            raise ResponseChainError("链已结算,不能再加入链节")
        if self._sealed:
            return False
        if len(self._links) >= self._max_links:
            self._sealed = True
            return False
        if self._links and self._links[-1].cancelled:
            # 已取消的链尾不能承接新响应；保留既有链节供正常结算。
            self._sealed = True
            return False
        if self._links and not self._links[-1].entry.can_be_responded:
            # 链尾声明不可被响应：后续链节不能接上来，链尾封死。
            self._sealed = True
            return False
        if self._links:
            tail = self._links[-1].entry
            check_tail = tail.tail_available or tail.available
            if check_tail is not None and not check_tail():
                self._sealed = True
                return False
        if entry.on_activate is not None and not entry.on_activate():
            return False
        parent = self._links[-1].number if self._links else 0
        self._links.append(
            ChainLink(
                len(self._links) + 1,
                entry,
                parent=parent,
                input_state=dict(state or {}),
            )
        )
        if entry.seals_chain:
            self._sealed = True
        return True

    def resolve(
        self,
        before_link: Callable[[ChainLink], None] | None = None,
        on_skip: Callable[[ChainLink], None] | None = None,
    ) -> tuple[ChainLink, ...]:
        if self._resolved:
            raise ResponseChainError("链已经结算过")
        self._resolved = True
        self._sealed = True
        for link in reversed(self._links):
            if link.cancelled:
                continue
            if before_link is not None:
                before_link(link)
            if link.entry.available is not None and not link.entry.available():
                if on_skip is not None:
                    on_skip(link)
                continue
            link.entry.resolve()
        return tuple(self._links)
