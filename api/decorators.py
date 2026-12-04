"""插件向平台声明 Web 内容的唯一入口。

一个类，两个装饰器：

    @PluginWeb.page(body="...", layout="wide", stylesheets=(...))
    def baike() -> PageSpec:
        return PageSpec("baike", "百科", "/baike", plugin="xiuxian")

    @PluginWeb.view(body="...", layout="full")
    def battle_detail() -> PageSpec:
        return PageSpec("battle", "战报", "/battle/{report_id}", plugin="xiuxian")

被装饰函数返回 `PageSpec`（页面身份），装饰器负责把正文、版式与资源配上去。
插件归属只写一次（在 `PageSpec.plugin` 里），没有额外的 key 参数。

装饰器在定义时只登记声明，不碰路由；`api/router.py` 启动时统一装配。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from .page_contrib import PageContribution, PageView, declare_page, declare_view
from .pages import PageSpec


def _page(
    spec_builder: Callable[[], PageSpec],
    *,
    body: str,
    layout: str,
    stylesheets: Sequence[str],
    module: str,
    image_sources: Sequence[str],
) -> None:
    spec = spec_builder()
    declare_page(
        spec.plugin,
        PageContribution(
            spec=spec,
            body=body,
            layout=layout,
            stylesheets=tuple(stylesheets),
            module=module,
            image_sources=tuple(image_sources),
        ),
    )


def _view(
    spec_builder: Callable[[], PageSpec],
    *,
    body: str,
    layout: str,
    stylesheets: Sequence[str],
    module: str,
    image_sources: Sequence[str],
) -> None:
    spec = spec_builder()
    declare_view(
        spec.plugin,
        PageView(
            spec=spec,
            body=body,
            layout=layout,
            stylesheets=tuple(stylesheets),
            module=module,
            image_sources=tuple(image_sources),
        ),
    )


def _declared(
    declare, body: str, layout: str, stylesheets: Sequence[str],
    module: str, image_sources: Sequence[str],
) -> Callable:
    """菜单页与详情页共用的装饰器外壳：登记一次，原样返回被装饰函数。"""

    def decorate(builder: Callable[[], PageSpec]) -> Callable[[], PageSpec]:
        declare(
            builder,
            body=body,
            layout=layout,
            stylesheets=stylesheets,
            module=module,
            image_sources=image_sources,
        )
        return builder

    return decorate


class PluginWeb:
    """插件 Web 声明入口：菜单页与动态详情页。"""

    @staticmethod
    def page(
        *,
        body: str,
        layout: str = "page",
        stylesheets: Sequence[str] = (),
        module: str = "",
        image_sources: Sequence[str] = (),
    ) -> Callable:
        """声明一个菜单页；被装饰函数返回该页的 `PageSpec`。"""

        return _declared(_page, body, layout, stylesheets, module, image_sources)

    @staticmethod
    def view(
        *,
        body: str,
        layout: str = "page",
        stylesheets: Sequence[str] = (),
        module: str = "",
        image_sources: Sequence[str] = (),
    ) -> Callable:
        """声明一个动态详情页；被装饰函数返回该页的 `PageSpec`。"""

        return _declared(_view, body, layout, stylesheets, module, image_sources)


__all__ = ["PluginWeb"]
