"""微服务的初始化守卫基类。

每个核心/玩法服务都要：记一个 `_initialized` 标志、在入口处拒绝未初始化调用、
在 initialize 开头拒绝重复初始化。三件事全国一样，**只有报错文案不同**——
原文案有的是「炼丹核心微服务尚未初始化」，有的是「闭关玩法尚未初始化」，
各服务自己定的叫法不一样，所以文案由子类逐字给出，基类不拼。

用法：

    class AlchemyService(InitializedService):
        def __init__(self, data):
            # 第一个参数是「尚未初始化」的完整文案，第二个是「已经初始化」的
            super().__init__(
                "炼丹核心微服务尚未初始化",
                "炼丹核心微服务已经初始化",
            )
            self._data = data

        def initialize(self) -> AlchemyStatus:
            self._require_uninitialized()
            ...
            self._initialized = True
            return self.status()

        def brew(self, ...):
            self._require_initialized()
            ...
"""

from __future__ import annotations


class InitializedService:
    """带初始化标记与两条守卫的服务基类。"""

    def __init__(self, missing: str, already: str) -> None:
        #: 未初始化时的完整报错文案。
        self._missing_message = missing
        #: 重复初始化时的完整报错文案。
        self._already_message = already
        self._initialized = False

    @property
    def initialized(self) -> bool:
        """是否已经完成初始化。"""

        return self._initialized

    def _require_initialized(self) -> None:
        """未初始化时直接报错；每个对外入口开头调一次。"""

        if not self._initialized:
            raise RuntimeError(self._missing_message)

    def _require_uninitialized(self) -> None:
        """重复初始化时直接报错；每个 `initialize` 开头调一次。"""

        if self._initialized:
            raise RuntimeError(self._already_message)


__all__ = ["InitializedService"]
