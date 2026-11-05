"""网页资源开关：命令与展示；开关事实在 core/visibility。

**语义**：一条全局开关，管住所有「网页直接读你的数据」的页面，页面不各造一个。
本包只做文案、参数与命令编排；「谁开了、开关怎么写」由核心服务解释。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from game.core.data import JsonDataError, JsonDataService
from game.core.visibility import (
    VisibilityConflictError,
    VisibilityError,
    VisibilityService,
)

from .contracts import (
    WangyeConflictError,
    WangyeError,
    WangyeScope,
    WebTool,
    WebToolGroup,
    WebToolsPage,
)

#: 网页工具页的固定白名单；数据只能指向这些公开路由，避免展示数据变成任意链接。
TOOL_PAGES = frozenset(
    {
        "baike",
        "assembly",
        "butian",
        "lianzhen",
        "wanzhen",
        "lingbao",
        "lingtian",
        "tongquetai",
        "jiaoyi",
        "static/tool/info/index.html",
    }
)


class WangyeFeature:
    def __init__(self, data: JsonDataService, visibility: VisibilityService) -> None:
        self._data = data
        self._visibility = visibility
        self._copy: Mapping[str, object] | None = None
        self._tools_page: WebToolsPage | None = None

    def initialize(self) -> None:
        if self._copy is not None:
            raise RuntimeError("网页资源开关玩法已经初始化")
        if not self._visibility.status():
            raise RuntimeError("网页可见性核心必须先于网页资源开关玩法启动")
            # 数据集返回的是「文件名到正文」的视图，正文那一层要按文件名取（文本.json → '文本'）。
        copy = self._data.dataset("网页资源开关展示").get("文本")
        if not isinstance(copy, Mapping):
            raise JsonDataError("网页资源开关展示缺少文本.json")
        for group in ("公开", "错误"):
            if not isinstance(copy.get(group), Mapping):
                raise JsonDataError(f"网页资源开关展示缺少一组文案：{group }")
        self._copy = copy
        self._tools_page = _load_tools_page(self._data)

    def copy(self, section: str, key: str) -> str:
        if self._copy is None:
            raise RuntimeError("网页资源开关玩法尚未初始化")
        group = self._copy.get(section)
        value = group.get(key) if isinstance(group, Mapping) else None
        if not isinstance(value, str):
            raise JsonDataError(f"网页资源开关展示缺少文案：{section }.{key }")
        return value

    def tool_page(self) -> WebToolsPage:
        if self._tools_page is None:
            raise RuntimeError("网页资源开关玩法尚未初始化")
        return self._tools_page

    async def is_public(self, game_user_id: str) -> bool:
        return await self._visibility.is_public(game_user_id)

    async def scopes(self) -> list[WangyeScope]:
        """已公开的人。没人开就是空清单——页面据此显示「还没有人公开」。"""

        return [
            WangyeScope(scope.game_user_id, scope.name)
            for scope in await self._visibility.scopes()
        ]

    async def set_public(
        self, game_user_id: str, request_id: str, enabled: bool
    ) -> bool:
        """开或关。两个命令各管一头，所以这里收的是明确的目标状态，不是取反。"""

        try:
            return await self._visibility.set_public(game_user_id, request_id, enabled)
        except VisibilityConflictError as exc:
            raise WangyeConflictError(str(exc)) from exc
        except VisibilityError as exc:
            raise WangyeError(str(exc)) from exc


def _load_tools_page(data: JsonDataService) -> WebToolsPage:
    dataset = data.dataset("网页工具展示")
    body = dataset.get("工具")
    if not isinstance(body, Mapping):
        raise JsonDataError("网页工具展示缺少工具.json")

    title = _required_text(body.get("标题"), "网页工具展示.标题")
    intro = _required_text(body.get("说明"), "网页工具展示.说明")
    switch_title = _required_text(body.get("开关标题"), "网页工具展示.开关标题")
    status = body.get("状态")
    if not isinstance(status, Mapping):
        raise JsonDataError("网页工具展示.状态 必须是对象")
    public_label = _required_text(status.get("公开"), "网页工具展示.状态.公开")
    closed_label = _required_text(status.get("关闭"), "网页工具展示.状态.关闭")

    groups_raw = body.get("分组")
    if isinstance(groups_raw, (str, bytes)) or not isinstance(groups_raw, Sequence):
        raise JsonDataError("网页工具展示.分组 必须是数组")
    if not groups_raw:
        raise JsonDataError("网页工具展示.分组 不能为空")

    group_names: set[str] = set()
    tool_names: set[str] = set()
    pages: set[str] = set()
    groups: list[WebToolGroup] = []
    for index, group_raw in enumerate(groups_raw):
        label = f"网页工具展示.分组[{index }]"
        if not isinstance(group_raw, Mapping):
            raise JsonDataError(f"{label } 必须是对象")
        group_name = _required_text(group_raw.get("名称"), f"{label }.名称")
        if group_name in group_names:
            raise JsonDataError(f"网页工具展示.分组名称重复：{group_name }")
        group_names.add(group_name)

        tools_raw = group_raw.get("工具")
        if isinstance(tools_raw, (str, bytes)) or not isinstance(tools_raw, Sequence):
            raise JsonDataError(f"{label }.工具 必须是数组")
        if not tools_raw:
            raise JsonDataError(f"{label }.工具 不能为空")

        tools: list[WebTool] = []
        for tool_index, tool_raw in enumerate(tools_raw):
            item_label = f"{label }.工具[{tool_index }]"
            if not isinstance(tool_raw, Mapping):
                raise JsonDataError(f"{item_label } 必须是对象")
            name = _required_text(tool_raw.get("名称"), f"{item_label }.名称")
            page = _required_text(tool_raw.get("页面"), f"{item_label }.页面")
            summary = _required_text(tool_raw.get("说明"), f"{item_label }.说明")
            if page not in TOOL_PAGES:
                raise JsonDataError(f"{item_label }.页面 未登记：{page }")
            if name in tool_names:
                raise JsonDataError(f"网页工具展示.工具名称重复：{name }")
            if page in pages:
                raise JsonDataError(f"网页工具展示.工具页面重复：{page }")
            tool_names.add(name)
            pages.add(page)
            tools.append(WebTool(name, page, summary))
        groups.append(WebToolGroup(group_name, tuple(tools)))

    return WebToolsPage(
        title,
        intro,
        switch_title,
        public_label,
        closed_label,
        tuple(groups),
    )


def _required_text(value: object, label: str) -> str:
    if not isinstance(value, str):
        raise JsonDataError(f"{label } 必须是文本")
    text = value.strip()
    if not text:
        raise JsonDataError(f"{label } 不能为空")
    return text


__all__ = ["TOOL_PAGES", "WangyeFeature"]
