"""xiuxian 组件的页面入口注册；平台 api 不直接拥有这些页面。"""

from __future__ import annotations

from urllib.parse import quote

from api import PageSpec
from launch.paths import public_url

from .contributions import _PAGES


_PAGES_BY_KEY = {spec.key: spec for spec, *_ in _PAGES}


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
