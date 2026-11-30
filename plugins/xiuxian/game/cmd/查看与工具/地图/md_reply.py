"""投影地图的地点名称和命令参数。"""

from collections.abc import Iterable

from message.md_templates import markdown_literal


def location_links(names: Iterable[str]) -> list[dict[str, str]]:
    return [{"名称": markdown_literal(name), "地点参数": name} for name in names]
