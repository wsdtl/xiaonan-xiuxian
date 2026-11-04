"""判据 迁移-044｜网页工具

域：网页
规则来源：当前代码行为与该领域测试
判什么：网页工具入口、行内链接与全局开关。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：网页工具规则被违反，但当前检查未报错。
"""

from __future__ import annotations

from pathlib import Path

from game.cmd.help_registry import help_registry
from game.cmd.查看与工具.网页资源开关 import reply
from launch.paths import public_url
from main import create_app
from message.renderers.plain_text import render_plain_text
from message.schema import Link


def _tool_pages(services) -> list[str]:
    page = services.features.wangye.tool_page()
    return [tool.page for group in page.groups for tool in group.tools]


def _static_dirs() -> set[str]:
    root = Path("static/tool")
    return {path.name for path in root.iterdir() if path.is_dir()}


#: 装配台的公开地址与目录名不同；其余工具页的地址就是目录名。
_ROUTE_DIRS = {"assembly": "zhuangpei"}


def _page_key(page: str) -> str:
    if page.startswith("static/tool/"):
        return page.split("/")[2]
    return _ROUTE_DIRS.get(page, page)


def test_web_tools_command_is_registered() -> None:
    create_app()
    entry = help_registry.find("网页工具")
    assert entry is not None
    assert entry.spec.category == "查看与工具"
    assert entry.spec.usage == ("网页工具",)
    assert help_registry.find("网页公开") is None


def test_web_tools_list_covers_every_static_page(services) -> None:
    page = services.features.wangye.tool_page()
    assert page.title == "网页工具"
    assert page.switch_title == "公开开关"
    assert page.public_label == "已公开"
    assert page.closed_label == "已关闭"
    assert [group.name for group in page.groups] == [
        "查看",
        "修行",
        "宗门",
        "特殊地点",
        "行动",
    ]

    pages = _tool_pages(services)
    assert len(pages) == 11
    assert len(set(pages)) == 11
    assert {_page_key(value) for value in pages} == _static_dirs()


def test_web_tools_message_uses_links_and_shows_switch_state(services) -> None:
    feature = services.features.wangye
    page = feature.tool_page()
    expected = [
        public_url(tool.page)
        for group in page.groups
        for tool in group.tools
    ]

    opened = reply.tool_list(feature, True).document
    links = [
        span
        for block in opened.blocks
        for line in getattr(block, "lines", ())
        for span in line.content
        if isinstance(span, Link)
    ]
    assert [link.url for link in links] == expected
    assert len(links) == 11

    text = render_plain_text(opened)
    assert "已公开" in text
    assert "网页资源公开" in text
    assert "网页资源关闭" in text

    closed_text = render_plain_text(reply.tool_list(feature, False).document)
    assert "已关闭" in closed_text

COVERS = (
    "game/cmd/",
    "launch/",
    "message/",
)
ALWAYS = False
