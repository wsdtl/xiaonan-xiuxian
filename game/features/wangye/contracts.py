from __future__ import annotations

from dataclasses import dataclass


class WangyeError(ValueError):
    pass


class WangyeConflictError(RuntimeError):
    pass


@dataclass(frozen=True)
class WangyeScope:
    game_user_id: str
    name: str


@dataclass(frozen=True)
class WebTool:
    """一个可点的网页工具；页面是公开路由键，不是完整地址。"""

    name: str
    page: str
    summary: str


@dataclass(frozen=True)
class WebToolGroup:
    """工具分组；分组顺序就是展示顺序。"""

    name: str
    tools: tuple[WebTool, ...]


@dataclass(frozen=True)
class WebToolsPage:
    """网页工具页的标题、说明、开关文案与分组。"""

    title: str
    intro: str
    switch_title: str
    public_label: str
    closed_label: str
    groups: tuple[WebToolGroup, ...]


__all__ = [
    "WangyeConflictError",
    "WangyeError",
    "WangyeScope",
    "WebTool",
    "WebToolGroup",
    "WebToolsPage",
]
