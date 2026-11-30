"""组件 Markdown 分支渲染：组件 key 与模板根都来自 GamePaths。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from message import MarkdownTemplate, PluginTemplates
from plugins.xiuxian.game.paths import current


def load_branch(branch: str) -> MarkdownTemplate:
    paths = current()
    return PluginTemplates(paths.templates_root / paths.plugin).load(branch)


def render_branch(
    exit_key: str,
    values: Mapping[str, Any] | None = None,
) -> str:
    return load_branch(exit_key).render(values)


__all__ = ["load_branch", "render_branch"]
