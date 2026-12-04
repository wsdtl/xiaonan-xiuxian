"""xiuxian 页面清单：每个页面一个目录，正文与资源写在一处。

`pages/<目录>/page.html` 是正文片段，`style.css` / `app.js` 是同目录资源，
对外统一挂在 `/g/xiuxian/pages/<目录>/` 下。
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from api import PageSpec, PluginWeb
from launch.paths import public_url

_WEB_ROOT = Path(__file__).resolve().parents[1] / "web"


def _body(folder: str, *, name: str = "page") -> str:
    return (_WEB_ROOT / folder / f"{name}.html").read_text(encoding="utf-8")


@PluginWeb.page(body=_body("baike"), layout="wide",
                stylesheets=("tool/baike/style.css"), module="tool/baike/app.js")
def _baike() -> PageSpec:
    return PageSpec("baike", "百科", "/baike", plugin="xiuxian", menu_group="资料")


@PluginWeb.page(body=_body("astral"), layout="full",
                stylesheets=("astral/style.css"), module="astral/app.js")
def _astral() -> PageSpec:
    return PageSpec("astral", "观星", "/astral", plugin="xiuxian", menu_group="资料")


@PluginWeb.page(body=_body("world-map"), layout="full",
                stylesheets=("world-map/style.css"), module="world-map/app.js")
def _world_map() -> PageSpec:
    return PageSpec(
        "world_map", "世界地图", "/world-map", plugin="xiuxian", menu_group="资料")


@PluginWeb.page(body=_body("battle", name="index"), module="battle-report/index-form.js")
def _battle() -> PageSpec:
    return PageSpec("battle", "战报", "/battle", plugin="xiuxian", menu_group="资料")


@PluginWeb.page(body=_body("info"), layout="full",
                stylesheets=("tool/info/style.css"), module="tool/info/app.js")
def _info() -> PageSpec:
    return PageSpec("info", "玩法说明", "/info", plugin="xiuxian", menu_group="资料")


@PluginWeb.page(body=_body("assembly"), layout="wide",
                stylesheets=("tool/zhuangpei/style.css"), module="tool/zhuangpei/app.js")
def _assembly() -> PageSpec:
    return PageSpec("assembly", "装配台", "/assembly", plugin="xiuxian", menu_group="修行")


@PluginWeb.page(body=_body("lingbao"), module="tool/lingbao/app.js")
def _lingbao() -> PageSpec:
    return PageSpec("lingbao", "灵宝", "/lingbao", plugin="xiuxian", menu_group="修行")


@PluginWeb.page(body=_body("wanzhen"), module="tool/wanzhen/app.js")
def _wanzhen() -> PageSpec:
    return PageSpec("wanzhen", "万珍殿", "/wanzhen", plugin="xiuxian", menu_group="宗门")


@PluginWeb.page(body=_body("lianzhen"), module="tool/lianzhen/app.js")
def _lianzhen() -> PageSpec:
    return PageSpec("lianzhen", "演阵台", "/lianzhen", plugin="xiuxian", menu_group="宗门")


@PluginWeb.page(body=_body("butian"), module="tool/butian/app.js")
def _butian() -> PageSpec:
    return PageSpec("butian", "补天", "/butian", plugin="xiuxian", menu_group="特殊地点")


@PluginWeb.page(body=_body("tongquetai"), module="tool/tongquetai/app.js")
def _tongquetai() -> PageSpec:
    return PageSpec(
        "tongquetai", "铜雀台", "/tongquetai", plugin="xiuxian", menu_group="特殊地点")


@PluginWeb.page(body=_body("jiaoyi"), module="tool/jiaoyi/app.js")
def _jiaoyi() -> PageSpec:
    return PageSpec("jiaoyi", "交易", "/jiaoyi", plugin="xiuxian", menu_group="坊市")


_PAGES = (
    _baike, _astral, _world_map, _battle, _info, _assembly,
    _lingbao, _wanzhen, _lianzhen, _butian, _tongquetai, _jiaoyi)
_PAGES_BY_KEY = {builder().key: builder() for builder in _PAGES}


def page_spec(key: str) -> PageSpec:
    try:
        return _PAGES_BY_KEY[key]
    except KeyError as exc:
        raise KeyError(f"页面未声明：{key}") from exc


def page_path(key: str) -> str:
    return page_spec(key).path


def public_page_url(key: str, *parts: object) -> str:
    """按插件页面键生成公开链接，详情路径沿用页面入口。"""
    return public_url(page_path(key), *parts)


def battle_report_url(report_id: str) -> str:
    """按战报入口生成详情链接，编号编码为单个 URL 路径段。"""
    return public_page_url("battle", quote(report_id, safe=""))


__all__ = ["battle_report_url", "page_path", "page_spec", "public_page_url"]
