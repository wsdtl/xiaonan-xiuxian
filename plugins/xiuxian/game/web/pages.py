"""xiuxian 组件的页面入口注册；平台 api 不直接拥有这些页面。"""

from __future__ import annotations

from urllib.parse import quote

from api import PageSpec, register_page
from launch.paths import public_url

_SPECS = (
    PageSpec("baike", "百科", "/baike", plugin="xiuxian", menu_group="资料"),
    PageSpec("astral", "观星", "/astral", plugin="xiuxian", menu_group="资料"),
    PageSpec("world_map", "世界地图", "/world-map", plugin="xiuxian", menu_group="资料"),
    PageSpec("battle", "战报", "/battle", plugin="xiuxian", menu_group="资料"),
    PageSpec("info", "玩法说明", "/info", plugin="xiuxian", menu_group="资料"),
    PageSpec("assembly", "装配台", "/assembly", plugin="xiuxian", menu_group="工坊"),
    PageSpec("visibility", "网页资源开关", "/visibility", plugin="xiuxian", menu_group="工坊"),
    PageSpec("lingbao", "灵宝", "/lingbao", plugin="xiuxian", menu_group="洞天"),
    PageSpec("wanzhen", "万珍殿", "/wanzhen", plugin="xiuxian", menu_group="洞天"),
    PageSpec("lianzhen", "演阵台", "/lianzhen", plugin="xiuxian", menu_group="洞天"),
    PageSpec("lingtian", "灵田", "/lingtian", plugin="xiuxian", menu_group="洞天"),
    PageSpec("butian", "补天", "/butian", plugin="xiuxian", menu_group="洞天"),
    PageSpec("tongquetai", "铜雀台", "/tongquetai", plugin="xiuxian", menu_group="洞天"),
    PageSpec("jiaoyi", "交易", "/jiaoyi", plugin="xiuxian", menu_group="坊市"),
)


_PAGES_BY_KEY = {spec.key: spec for spec in _SPECS}


def page_spec(key: str) -> PageSpec:
    return _PAGES_BY_KEY[key]


def page_path(key: str) -> str:
    return page_spec(key).path


def public_page_url(key: str, *parts: object) -> str:
    """按插件页面键生成公开链接，详情路径沿用页面入口。"""
    return public_url(page_path(key), *parts)


def battle_report_url(report_id: str) -> str:
    """按战报入口生成详情链接，编号编码为单个 URL 路径段。"""
    return public_page_url("battle", quote(report_id, safe=""))


def register_pages() -> None:
    """模块只导入一次；重复调用会暴露页面 key/path 冲突。"""

    for spec in _SPECS:
        register_page(spec)


register_pages()


__all__ = ["battle_report_url", "page_path", "page_spec", "public_page_url", "register_pages"]
